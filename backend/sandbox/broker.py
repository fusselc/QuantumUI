"""Host-managed sandbox broker for Option C disposable Linux container isolation.

Runs on the host (outside both the FastAPI app container and the worker container) and
listens on a restricted local Unix-domain socket (`AF_UNIX`, mode `0o600` or `0o660`).

Security invariants:
- Never exposes the Docker socket to FastAPI or worker containers.
- Never accepts arbitrary image names, mounts, flags, env vars, or commands from clients.
- Enforces the fixed hardened container policy on every invocation:
    --rm --network none --read-only --tmpfs /tmp:rw,size=64m
    --user 10001:10001 --cap-drop ALL --security-opt no-new-privileges
    --memory 1g --memory-swap 1g --cpus 1 --pids-limit 64
- Enforces bounded admission/concurrency, a hard 10s wall-clock deadline, bounded
  streaming reads for both client requests (<= 256 KiB) and container stdout (<= 10 MiB),
  and unconditional `docker rm -f <container_name>` cleanup on completion, failure, or
  timeout.
- Uses Python 3.11 standard library only (plus internal pure-stdlib contract/policy
  constants).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import threading
import uuid
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

_BACKEND_DIR = str(Path(__file__).resolve().parents[1])
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from app.services.sandbox_contract import (  # noqa: E402
    MAX_SANDBOX_PAYLOAD_BYTES,
    SANDBOX_CONTRACT_VERSION,
    SandboxContractError,
    parse_execution_contract_json,
    validate_execution_contract,
)
from app.services.sandbox_policy import (  # noqa: E402
    DEFAULT_BUILD_TIMEOUT_SECONDS,
    MAX_CIRCUIT_OPERATIONS,
    MAX_SIMULATOR_QUBITS,
)

BROKER_PROTOCOL_VERSION = "1.0.0"
DEFAULT_BROKER_SOCKET_PATH = "/run/quantumui-sandbox/broker.sock"
DEFAULT_WORKER_IMAGE = "quantumui-sandbox-worker:local"
DEFAULT_MAX_CONCURRENT = 4
DEFAULT_CONTAINER_TIMEOUT_SECONDS = DEFAULT_BUILD_TIMEOUT_SECONDS
MAX_BROKER_REQUEST_BYTES = 262_144
MAX_CONTAINER_STDERR_BYTES = 65_536
PROTECTION_FAILURE_EXIT_CODE = 2

CONTAINER_USER = "10001:10001"
CONTAINER_TMPFS_SPEC = "/tmp:rw,size=64m"  # noqa: S108
CONTAINER_NAME_PREFIX = "quantumui-sbx-"

_IMAGE_REF_RE = re.compile(r"^[a-z0-9][a-z0-9._/-]{0,127}(:[a-zA-Z0-9._-]{1,64}|@sha256:[0-9a-f]{64})?$")
_BROKER_REQUEST_KEYS = frozenset(
    {
        "protocol_version",
        "code",
        "simulate",
        "shots",
        "seed_simulator",
        "optimization_level",
    }
)
_FORBIDDEN_DOCKER_FLAGS = frozenset(
    {
        "-v",
        "--volume",
        "--volumes-from",
        "--mount",
        "--privileged",
        "--cap-add",
        "--device",
        "-e",
        "--env",
        "--env-file",
        "--entrypoint",
        "--pid",
        "--ipc",
        "--uts",
        "--userns",
        "-p",
        "--publish",
        "-P",
        "--publish-all",
    }
)


class SandboxBrokerError(RuntimeError):
    """Raised on invalid broker configuration, policy violations, or host socket errors."""


class _BrokerUnavailableError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def build_docker_run_command(docker_bin: str, image: str, container_name: str) -> list[str]:
    """Return the fixed, immutable Docker run command enforcing Option C isolation."""
    return [
        docker_bin,
        "run",
        "--rm",
        "-i",
        "--name",
        container_name,
        "--network",
        "none",
        "--read-only",
        "--tmpfs",
        CONTAINER_TMPFS_SPEC,
        "--user",
        CONTAINER_USER,
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--memory",
        "1g",
        "--memory-swap",
        "1g",
        "--cpus",
        "1",
        "--pids-limit",
        "64",
        image,
    ]


def validate_docker_run_policy(cmd: Sequence[str], *, expected_image: str) -> None:
    """Fail closed if a Docker command deviates from the required Option C isolation policy."""
    if len(cmd) < 4 or cmd[1] != "run":
        raise SandboxBrokerError("Container policy violation: command must be 'docker run'.")

    if cmd[-1] != expected_image:
        raise SandboxBrokerError(
            "Container policy violation: final argument must be the fixed worker image with no command override."
        )

    flags_slice = list(cmd[2:-1])
    for arg in flags_slice:
        flag_name = arg.split("=", 1)[0]
        if flag_name in _FORBIDDEN_DOCKER_FLAGS or "docker.sock" in arg:
            raise SandboxBrokerError(f"Container policy violation: forbidden flag or argument '{arg}'.")

    required_bool_flags = {"--rm", "-i", "--read-only"}
    required_kv_flags = {
        "--network": "none",
        "--tmpfs": CONTAINER_TMPFS_SPEC,
        "--user": CONTAINER_USER,
        "--cap-drop": "ALL",
        "--security-opt": "no-new-privileges",
        "--memory": "1g",
        "--memory-swap": "1g",
        "--cpus": "1",
        "--pids-limit": "64",
    }

    seen_bool: set[str] = set()
    seen_kv: dict[str, str] = {}
    idx = 0
    while idx < len(flags_slice):
        arg = flags_slice[idx]
        if arg in required_bool_flags:
            seen_bool.add(arg)
            idx += 1
            continue
        if arg in required_kv_flags or arg == "--name":
            if idx + 1 >= len(flags_slice):
                raise SandboxBrokerError(f"Container policy violation: missing value for '{arg}'.")
            seen_kv[arg] = flags_slice[idx + 1]
            idx += 2
            continue
        raise SandboxBrokerError(f"Container policy violation: unexpected flag '{arg}'.")

    missing_bool = sorted(required_bool_flags - seen_bool)
    if missing_bool:
        raise SandboxBrokerError(f"Container policy violation: missing required flag(s): {', '.join(missing_bool)}.")

    container_name = seen_kv.get("--name", "")
    if not container_name.startswith(CONTAINER_NAME_PREFIX):
        raise SandboxBrokerError("Container policy violation: missing managed container --name.")

    for key, expected_val in required_kv_flags.items():
        actual_val = seen_kv.get(key)
        if actual_val != expected_val:
            raise SandboxBrokerError(
                f"Container policy violation: flag '{key}' must be '{expected_val}' (got {actual_val!r})."
            )


def _build_docker_cli_env() -> dict[str, str]:
    """Pass only minimal host CLI env vars to `docker`; never forward app secrets."""
    env: dict[str, str] = {}
    for key in ("PATH", "DOCKER_HOST", "DOCKER_CONFIG", "DOCKER_CONTEXT", "HOME", "TMPDIR", "SYSTEMROOT", "WINDIR"):
        value = os.environ.get(key)
        if value:
            env[key] = value
    return env


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite numeric constant '{token}' is not allowed.")


def _parse_broker_request(raw_bytes: bytes) -> dict[str, Any]:
    if len(raw_bytes) > MAX_BROKER_REQUEST_BYTES:
        raise ValueError(
            f"Broker request size ({len(raw_bytes)} bytes) exceeds limit of {MAX_BROKER_REQUEST_BYTES} bytes."
        )
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Broker request is not valid UTF-8: {exc}") from exc
    try:
        parsed = json.loads(text, parse_constant=_reject_non_finite_constant)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Broker request is not valid JSON: {exc}") from exc

    if not isinstance(parsed, dict):
        raise ValueError("Broker request must be a JSON object.")

    keys = frozenset(parsed.keys())
    missing = sorted(_BROKER_REQUEST_KEYS - keys)
    extra = sorted(keys - _BROKER_REQUEST_KEYS)
    if missing:
        raise ValueError(f"Broker request missing required field(s): {', '.join(missing)}.")
    if extra:
        raise ValueError(f"Broker request contains forbidden/unexpected field(s): {', '.join(extra)}.")

    if parsed["protocol_version"] != BROKER_PROTOCOL_VERSION:
        raise ValueError(
            f"Unsupported broker protocol_version '{parsed['protocol_version']}'; expected '{BROKER_PROTOCOL_VERSION}'."
        )

    code = parsed["code"]
    if not isinstance(code, str) or not code.strip():
        raise ValueError("Field 'code' must be a non-empty string.")

    simulate = parsed["simulate"]
    if not isinstance(simulate, bool):
        raise ValueError("Field 'simulate' must be a boolean.")

    shots = parsed["shots"]
    seed_simulator = parsed["seed_simulator"]
    optimization_level = parsed["optimization_level"]
    if simulate:
        if isinstance(shots, bool) or not isinstance(shots, int) or not 1 <= shots <= 100_000:
            raise ValueError("Field 'shots' must be an integer between 1 and 100000 when simulate=true.")
        if seed_simulator is not None and (
            isinstance(seed_simulator, bool)
            or not isinstance(seed_simulator, int)
            or not 0 <= seed_simulator <= 2_147_483_647
        ):
            raise ValueError("Field 'seed_simulator' must be null or an integer between 0 and 2147483647.")
        if (
            isinstance(optimization_level, bool)
            or not isinstance(optimization_level, int)
            or not 0 <= optimization_level <= 3
        ):
            raise ValueError("Field 'optimization_level' must be an integer between 0 and 3 when simulate=true.")
    else:
        if shots is not None or seed_simulator is not None or optimization_level is not None:
            raise ValueError(
                "Fields 'shots', 'seed_simulator', and 'optimization_level' must be null when simulate=false."
            )

    return {
        "code": code,
        "simulate": simulate,
        "shots": shots,
        "seed_simulator": seed_simulator,
        "optimization_level": optimization_level,
    }


def _envelope_unavailable(code: str, message: str) -> bytes:
    payload = {
        "protocol_version": BROKER_PROTOCOL_VERSION,
        "status": "unavailable",
        "contract": None,
        "broker_error": {"code": code, "message": message},
    }
    return json.dumps(payload, allow_nan=False).encode("utf-8")


def _envelope_completed(contract_dict: dict[str, Any]) -> bytes:
    payload = {
        "protocol_version": BROKER_PROTOCOL_VERSION,
        "status": "completed",
        "contract": contract_dict,
        "broker_error": None,
    }
    return json.dumps(payload, allow_nan=False).encode("utf-8")


def _synthetic_failed_contract(error_type: str, message: str) -> dict[str, Any]:
    contract = validate_execution_contract(
        {
            "schema_version": SANDBOX_CONTRACT_VERSION,
            "ok": False,
            "circuit_view": None,
            "measured": False,
            "counts": {},
            "circuit_depth": None,
            "transpiled_depth": None,
            "elapsed_ms": None,
            "noise_metadata": None,
            "runtime": {
                "simulator": "aer_simulator",
                "qiskit_version": "unknown",
                "qiskit_aer_version": "unknown",
            },
            "error": {"error_type": error_type, "message": message},
        }
    )
    return contract.to_dict()


def _read_socket_bounded(sock: socket.socket, *, max_bytes: int, chunk_size: int = 65_536) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        remaining = (max_bytes + 1) - total
        chunk = sock.recv(min(chunk_size, remaining))
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise ValueError(f"Broker request exceeded limit of {max_bytes} bytes while reading.")
        chunks.append(chunk)
    return b"".join(chunks)


def _read_pipe_bounded(
    stream: Any,
    *,
    max_bytes: int,
    on_overflow: Callable[[], None] | None = None,
    chunk_size: int = 65_536,
) -> tuple[bytes, bool]:
    if stream is None:
        return b"", False
    chunks: list[bytes] = []
    total = 0
    overflowed = False
    try:
        while True:
            remaining = (max_bytes + 1) - total
            chunk = stream.read(min(chunk_size, remaining))
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                overflowed = True
                if on_overflow is not None:
                    on_overflow()
                break
            chunks.append(chunk)
    except OSError:
        pass
    finally:
        try:
            stream.close()
        except OSError:
            pass
    return b"".join(chunks), overflowed


class SandboxBroker:
    """Host-managed Unix-domain-socket broker owning disposable sandbox containers."""

    def __init__(
        self,
        *,
        socket_path: str = DEFAULT_BROKER_SOCKET_PATH,
        image: str = DEFAULT_WORKER_IMAGE,
        max_concurrent: int = DEFAULT_MAX_CONCURRENT,
        timeout_seconds: float = DEFAULT_CONTAINER_TIMEOUT_SECONDS,
        socket_mode: int = 0o600,
        docker_bin: str | None = None,
        which_fn: Callable[[str], str | None] = shutil.which,
        run_fn: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
        popen_factory: Callable[..., Any] = subprocess.Popen,
    ) -> None:
        if not _IMAGE_REF_RE.match(image):
            raise SandboxBrokerError(f"Invalid worker image reference '{image}'.")
        if isinstance(max_concurrent, bool) or not isinstance(max_concurrent, int) or not 1 <= max_concurrent <= 32:
            raise SandboxBrokerError("max_concurrent must be an integer between 1 and 32.")
        if (
            isinstance(timeout_seconds, bool)
            or not isinstance(timeout_seconds, int | float)
            or not 0.05 <= float(timeout_seconds) <= DEFAULT_BUILD_TIMEOUT_SECONDS
        ):
            raise SandboxBrokerError(f"timeout_seconds must be in [0.05, {DEFAULT_BUILD_TIMEOUT_SECONDS}].")
        if socket_mode & 0o007 != 0:
            raise SandboxBrokerError(
                f"Refusing world-accessible broker socket mode {oct(socket_mode)}; use 0o600 or 0o660."
            )

        self._socket_path = socket_path
        self._image = image
        self._max_concurrent = max_concurrent
        self._timeout_seconds = float(timeout_seconds)
        self._socket_mode = socket_mode
        self._docker_bin = docker_bin
        self._which_fn = which_fn
        self._run_fn = run_fn
        self._popen_factory = popen_factory
        self._semaphore = threading.Semaphore(max_concurrent)
        self._stop_event = threading.Event()
        self._server_sock: socket.socket | None = None

    @property
    def socket_path(self) -> str:
        return self._socket_path

    @property
    def image(self) -> str:
        return self._image

    def _resolve_docker_bin(self) -> str:
        if self._docker_bin:
            return self._docker_bin
        resolved = self._which_fn("docker")
        if not resolved:
            raise _BrokerUnavailableError(
                "runtime_unavailable",
                "Docker CLI is not installed or not available to the host sandbox broker.",
            )
        return resolved

    def verify_runtime(self) -> str:
        """Verify Docker daemon, required cgroup protections, and non-root worker image."""
        docker_bin = self._resolve_docker_bin()
        cli_env = _build_docker_cli_env()

        try:
            info_proc = self._run_fn(
                [docker_bin, "info", "--format", "{{json .}}"],
                capture_output=True,
                text=True,
                timeout=5.0,
                env=cli_env,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise _BrokerUnavailableError(
                "runtime_unavailable",
                f"Docker daemon is unavailable to the sandbox broker: {exc}",
            ) from exc

        if info_proc.returncode != 0:
            raise _BrokerUnavailableError(
                "runtime_unavailable",
                "Docker daemon is unreachable from the sandbox broker.",
            )

        try:
            info_data = json.loads(info_proc.stdout)
        except json.JSONDecodeError as exc:
            raise _BrokerUnavailableError(
                "protection_missing",
                "Docker daemon returned unreadable runtime capability metadata.",
            ) from exc

        if not isinstance(info_data, dict):
            raise _BrokerUnavailableError(
                "protection_missing",
                "Docker daemon returned invalid runtime capability metadata.",
            )
        if info_data.get("MemoryLimit") is not True:
            raise _BrokerUnavailableError(
                "protection_missing",
                "Container runtime lacks cgroup MemoryLimit enforcement; refusing to run untrusted code.",
            )
        if info_data.get("SwapLimit") is False:
            raise _BrokerUnavailableError(
                "protection_missing",
                "Container runtime lacks cgroup SwapLimit enforcement; refusing to run untrusted code.",
            )
        if info_data.get("PidsLimit") is not True:
            raise _BrokerUnavailableError(
                "protection_missing",
                "Container runtime lacks cgroup PidsLimit enforcement; refusing to run untrusted code.",
            )

        try:
            inspect_proc = self._run_fn(
                [docker_bin, "image", "inspect", "--format", "{{.Config.User}}", self._image],
                capture_output=True,
                text=True,
                timeout=5.0,
                env=cli_env,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise _BrokerUnavailableError(
                "runtime_unavailable",
                f"Could not inspect sandbox worker image '{self._image}': {exc}",
            ) from exc

        if inspect_proc.returncode != 0:
            raise _BrokerUnavailableError(
                "runtime_unavailable",
                f"Sandbox worker image '{self._image}' is not available locally.",
            )

        image_user = inspect_proc.stdout.strip()
        if image_user != CONTAINER_USER:
            raise _BrokerUnavailableError(
                "protection_missing",
                f"Sandbox worker image '{self._image}' must configure USER {CONTAINER_USER} (got '{image_user}').",
            )

        return docker_bin

    def _force_remove_container(self, docker_bin: str, container_name: str) -> None:
        try:
            self._run_fn(
                [docker_bin, "rm", "-f", container_name],
                capture_output=True,
                text=True,
                timeout=5.0,
                env=_build_docker_cli_env(),
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass

    def _run_container(self, parsed_req: dict[str, Any]) -> bytes:
        docker_bin = self.verify_runtime()
        container_name = f"{CONTAINER_NAME_PREFIX}{uuid.uuid4().hex[:16]}"
        cmd = build_docker_run_command(docker_bin, self._image, container_name)
        validate_docker_run_policy(cmd, expected_image=self._image)

        entrypoint_payload = json.dumps(
            {
                "schema_version": SANDBOX_CONTRACT_VERSION,
                "code": parsed_req["code"],
                "simulate": parsed_req["simulate"],
                "shots": parsed_req["shots"],
                "seed_simulator": parsed_req["seed_simulator"],
                "optimization_level": parsed_req["optimization_level"],
                "timeout_seconds": self._timeout_seconds,
                "max_qubits": MAX_SIMULATOR_QUBITS,
                "max_operations": MAX_CIRCUIT_OPERATIONS,
            },
            allow_nan=False,
        ).encode("utf-8")

        try:
            proc = self._popen_factory(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=_build_docker_cli_env(),
            )
        except OSError as exc:
            raise _BrokerUnavailableError(
                "runtime_unavailable",
                f"Failed to launch container runtime: {exc}",
            ) from exc

        stdout_box: list[tuple[bytes, bool]] = []
        stderr_box: list[tuple[bytes, bool]] = []
        timed_out = False

        def _kill_proc() -> None:
            try:
                proc.kill()
            except OSError:
                pass

        stdout_thread = threading.Thread(
            target=lambda: stdout_box.append(
                _read_pipe_bounded(
                    proc.stdout,
                    max_bytes=MAX_SANDBOX_PAYLOAD_BYTES,
                    on_overflow=_kill_proc,
                )
            ),
            daemon=True,
        )
        stderr_thread = threading.Thread(
            target=lambda: stderr_box.append(
                _read_pipe_bounded(
                    proc.stderr,
                    max_bytes=MAX_CONTAINER_STDERR_BYTES,
                )
            ),
            daemon=True,
        )

        try:
            stdout_thread.start()
            stderr_thread.start()
            if proc.stdin is not None:
                try:
                    proc.stdin.write(entrypoint_payload)
                    proc.stdin.flush()
                except OSError:
                    pass
                finally:
                    try:
                        proc.stdin.close()
                    except OSError:
                        pass

            try:
                proc.wait(timeout=self._timeout_seconds)
            except subprocess.TimeoutExpired:
                timed_out = True
                _kill_proc()
                try:
                    proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if proc.poll() is None:
                _kill_proc()
            self._force_remove_container(docker_bin, container_name)
            stdout_thread.join(timeout=2.0)
            stderr_thread.join(timeout=2.0)

        stdout_bytes, stdout_overflow = stdout_box[0] if stdout_box else (b"", False)
        stderr_bytes, _stderr_overflow = stderr_box[0] if stderr_box else (b"", False)
        stderr_text = stderr_bytes.decode("utf-8", errors="replace")

        if timed_out:
            return _envelope_completed(
                _synthetic_failed_contract(
                    "TimeoutError",
                    f"Circuit execution timed out after {self._timeout_seconds:.1f}s in the isolated container sandbox "
                    "and was terminated safely.",
                )
            )

        if stdout_overflow:
            raise _BrokerUnavailableError(
                "oversized_output",
                f"Container sandbox output exceeded the {MAX_SANDBOX_PAYLOAD_BYTES}-byte limit.",
            )

        if proc.returncode == PROTECTION_FAILURE_EXIT_CODE or "SandboxProtectionError" in stderr_text:
            detail = stderr_text.strip() or "Required container or Linux resource protections could not be verified."
            raise _BrokerUnavailableError("protection_missing", detail)

        if not stdout_bytes.strip():
            if proc.returncode in (-9, 137) or "MemoryError" in stderr_text:
                return _envelope_completed(
                    _synthetic_failed_contract(
                        "MemoryError",
                        "Circuit execution exceeded the container sandbox memory limit.",
                    )
                )
            raise _BrokerUnavailableError(
                "runtime_unavailable",
                f"Container sandbox exited unexpectedly (code {proc.returncode}) without returning a contract.",
            )

        expected_shots = parsed_req["shots"] if parsed_req["simulate"] else None
        try:
            contract = parse_execution_contract_json(
                stdout_bytes,
                shots=expected_shots,
                max_qubits=MAX_SIMULATOR_QUBITS,
                max_operations=MAX_CIRCUIT_OPERATIONS,
            )
        except SandboxContractError as exc:
            raise _BrokerUnavailableError(
                "invalid_contract",
                f"Container sandbox emitted an invalid contract payload: {exc}",
            ) from exc

        return _envelope_completed(contract.to_dict())

    def handle_request_bytes(self, raw_bytes: bytes) -> bytes:
        """Process one serialized client request and return the serialized broker envelope."""
        try:
            parsed = _parse_broker_request(raw_bytes)
        except ValueError as exc:
            return _envelope_unavailable("invalid_request", str(exc))

        if not self._semaphore.acquire(blocking=False):
            return _envelope_unavailable(
                "broker_busy",
                f"Container sandbox broker is at capacity ({self._max_concurrent} concurrent run(s)). Retry shortly.",
            )

        try:
            return self._run_container(parsed)
        except _BrokerUnavailableError as exc:
            return _envelope_unavailable(exc.code, exc.message)
        except SandboxBrokerError as exc:
            return _envelope_unavailable("protection_missing", str(exc))
        finally:
            self._semaphore.release()

    def handle_client_socket(self, conn: socket.socket) -> None:
        """Read one bounded request from `conn`, execute, write response envelope, and close."""
        try:
            conn.settimeout(self._timeout_seconds + 5.0)
            try:
                raw_req = _read_socket_bounded(conn, max_bytes=MAX_BROKER_REQUEST_BYTES)
            except ValueError as exc:
                response = _envelope_unavailable("invalid_request", str(exc))
            else:
                response = self.handle_request_bytes(raw_req)
            try:
                conn.sendall(response)
                conn.shutdown(socket.SHUT_WR)
            except OSError:
                pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def stop(self) -> None:
        self._stop_event.set()
        sock = self._server_sock
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def serve_unix_socket(self, *, ready_event: threading.Event | None = None) -> None:
        """Bind a restricted local AF_UNIX socket and serve client connections until stopped."""
        af_unix: int | None = getattr(socket, "AF_UNIX", None)
        if af_unix is None:
            raise SandboxBrokerError(
                "Container sandbox broker requires POSIX Unix-domain sockets (AF_UNIX is unavailable on this platform)."
            )

        sock_path = Path(self._socket_path)
        if not sock_path.is_absolute():
            raise SandboxBrokerError(f"Broker socket path must be absolute (got '{self._socket_path}').")
        if len(str(sock_path).encode("utf-8")) > 100:
            raise SandboxBrokerError("Broker socket path exceeds 100-byte AF_UNIX safety limit.")

        parent = sock_path.parent
        parent.mkdir(parents=True, exist_ok=True, mode=0o750 if (self._socket_mode & 0o060) else 0o700)

        if sock_path.exists() or sock_path.is_symlink():
            st = os.lstat(sock_path)
            if not stat.S_ISSOCK(st.st_mode):
                raise SandboxBrokerError(f"Refusing to overwrite non-socket file at '{sock_path}'.")
            sock_path.unlink()

        server = socket.socket(af_unix, socket.SOCK_STREAM)
        self._server_sock = server
        self._stop_event.clear()
        old_umask = os.umask(0o177 if self._socket_mode == 0o600 else 0o117)
        try:
            server.bind(str(sock_path))
            os.chmod(sock_path, self._socket_mode)
            server.listen(min(self._max_concurrent * 2, 32))
            server.settimeout(0.25)
        finally:
            os.umask(old_umask)

        if ready_event is not None:
            ready_event.set()

        try:
            while not self._stop_event.is_set():
                try:
                    conn, _addr = server.accept()
                except TimeoutError:
                    continue
                except OSError:
                    if self._stop_event.is_set():
                        break
                    raise
                threading.Thread(target=self.handle_client_socket, args=(conn,), daemon=True).start()
        finally:
            try:
                server.close()
            except OSError:
                pass
            self._server_sock = None
            try:
                if sock_path.exists():
                    sock_path.unlink()
            except OSError:
                pass


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="QuantumUI host-managed container sandbox broker.")
    parser.add_argument(
        "--socket-path",
        default=os.getenv("QUANTUMUI_BROKER_SOCKET", DEFAULT_BROKER_SOCKET_PATH),
        help="Absolute Unix-domain socket path to listen on.",
    )
    parser.add_argument(
        "--image",
        default=os.getenv("QUANTUMUI_SANDBOX_IMAGE", DEFAULT_WORKER_IMAGE),
        help="Fixed sandbox worker container image tag or digest.",
    )
    parser.add_argument(
        "--max-concurrent",
        type=int,
        default=int(os.getenv("QUANTUMUI_BROKER_MAX_CONCURRENT", str(DEFAULT_MAX_CONCURRENT))),
        help="Maximum simultaneous worker containers (1..32).",
    )
    parser.add_argument(
        "--socket-mode",
        default=os.getenv("QUANTUMUI_BROKER_SOCKET_MODE", "0600"),
        help="Octal permissions for the broker Unix socket (e.g. 0600 or 0660; world bits forbidden).",
    )
    args = parser.parse_args(argv)
    socket_mode = int(args.socket_mode, 8)

    broker = SandboxBroker(
        socket_path=args.socket_path,
        image=args.image,
        max_concurrent=args.max_concurrent,
        socket_mode=socket_mode,
    )
    broker.verify_runtime()

    def _handle_stop(_signum: int, _frame: Any) -> None:
        broker.stop()

    signal.signal(signal.SIGINT, _handle_stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_stop)

    broker.serve_unix_socket()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
