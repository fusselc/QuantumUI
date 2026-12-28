"""Disposable Linux container entrypoint for Option C sandboxed Qiskit execution.

Runs inside the non-root (`10001:10001`) read-only worker container under `python -I`:
1. Verifies container runtime protections (Linux OS, UID/GID 10001, read-only `/` and
   `/app`, writable `/tmp`). Fails closed with exit code 2 if missing.
2. Validates the bounded stdin request JSON and runs static AST `validate_code()`.
3. Spawns `sandbox_worker.py` in a scrubbed-env `python -I` subprocess with
   `require_linux_limits=True` (enforcing and verifying inner `RLIMIT_CPU` + `RLIMIT_AS`,
   `sys.addaudithook` tripwire, `FrozenModuleProxy` allowlist, and qubit/op/expanded-op
   gates).
4. Performs QPY loading and `NoiseModel` reconstruction INSIDE the container and emits
   ONLY a strictly validated versioned `SandboxExecutionContract` JSON payload on stdout
   — zero QPY bytes or reconstructable Kraus noise data ever leave the container.
"""

from __future__ import annotations

import base64
import io
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

# Ensure `/app` (or `backend/`) is importable under `python -I`.
_APP_ROOT = str(Path(__file__).resolve().parents[1])
if _APP_ROOT not in sys.path:
    sys.path.insert(0, _APP_ROOT)

from app.services.circuit_metadata import (  # noqa: E402
    build_circuit_view,
    build_sandbox_noise_metadata,
    build_sandbox_runtime_versions,
    map_sandbox_error_message,
)
from app.services.noise_serialization import deserialize_noise_model  # noqa: E402
from app.services.sandbox_contract import (  # noqa: E402
    MAX_ERROR_MESSAGE_CHARS,
    SANDBOX_CONTRACT_VERSION,
    SandboxContractError,
    validate_execution_contract,
)
from app.services.sandbox_policy import (  # noqa: E402
    DEFAULT_BUILD_TIMEOUT_SECONDS,
    LINUX_MEMORY_HEADROOM_BYTES,
    MAX_CIRCUIT_OPERATIONS,
    MAX_SIMULATOR_QUBITS,
    MAX_WORKER_STDOUT_BYTES,
)
from app.services.validation import validate_code  # noqa: E402
from qiskit import QuantumCircuit, qpy  # noqa: E402
from qiskit_aer.noise import NoiseModel  # noqa: E402

CONTAINER_SANDBOX_UID = 10001
CONTAINER_SANDBOX_GID = 10001
MAX_ENTRYPOINT_REQUEST_BYTES = 262_144
PROTECTION_FAILURE_EXIT_CODE = 2
WORKER_PATH = Path(__file__).resolve().parents[1] / "app" / "services" / "sandbox_worker.py"

_ENTRYPOINT_REQUEST_KEYS = frozenset(
    {
        "schema_version",
        "code",
        "simulate",
        "shots",
        "seed_simulator",
        "optimization_level",
        "timeout_seconds",
        "max_qubits",
        "max_operations",
    }
)


class SandboxProtectionError(RuntimeError):
    """Raised when required container or Linux kernel protections are absent."""


def _current_posix_ids() -> tuple[int, int, int, int]:
    if sys.platform == "win32":
        raise SandboxProtectionError("Container entrypoint requires a Linux host environment.")
    return (os.getuid(), os.geteuid(), os.getgid(), os.getegid())


def _is_path_read_only(directory: Path) -> bool:
    probe_path = directory / f".quantumui_ro_probe_{os.getpid()}"
    try:
        with probe_path.open("w", encoding="utf-8") as handle:
            handle.write("x")
    except OSError:
        return True
    try:
        probe_path.unlink()
    except OSError:
        pass
    return False


def _is_tmp_writable() -> bool:
    try:
        with tempfile.TemporaryDirectory(prefix="quantumui-probe-", dir="/tmp"):  # noqa: S108
            return True
    except OSError:
        return False


def _verify_container_runtime_protections(
    *,
    platform: str | None = None,
    ids: tuple[int, int, int, int] | None = None,
    probe_readonly_fn: Callable[[Path], bool] | None = None,
    probe_tmp_writable_fn: Callable[[], bool] | None = None,
) -> None:
    """Fail closed if required container isolation properties are not enforced."""
    active_platform = sys.platform if platform is None else platform
    if not active_platform.startswith("linux"):
        raise SandboxProtectionError(
            f"Container sandbox entrypoint requires Linux runtime protections (got '{active_platform}')."
        )

    uid, euid, gid, egid = _current_posix_ids() if ids is None else ids
    if (uid, euid, gid, egid) != (
        CONTAINER_SANDBOX_UID,
        CONTAINER_SANDBOX_UID,
        CONTAINER_SANDBOX_GID,
        CONTAINER_SANDBOX_GID,
    ):
        raise SandboxProtectionError(
            f"Container sandbox must run as non-root {CONTAINER_SANDBOX_UID}:{CONTAINER_SANDBOX_GID} "
            f"(got uid={uid}, euid={euid}, gid={gid}, egid={egid})."
        )

    ro_checker = _is_path_read_only if probe_readonly_fn is None else probe_readonly_fn
    for protected_dir in (Path("/"), Path("/app")):
        if not ro_checker(protected_dir):
            raise SandboxProtectionError(
                f"Container filesystem '{protected_dir}' is writable; --read-only root filesystem is required."
            )

    tmp_checker = _is_tmp_writable if probe_tmp_writable_fn is None else probe_tmp_writable_fn
    if not tmp_checker():
        raise SandboxProtectionError("Container /tmp tmpfs is unavailable or not writable.")


def _truncate_error_message(message: str) -> str:
    cleaned = message.strip() or "Circuit execution failed in the isolated container sandbox."
    if len(cleaned) <= MAX_ERROR_MESSAGE_CHARS:
        return cleaned
    return cleaned[: MAX_ERROR_MESSAGE_CHARS - 3] + "..."


def _build_worker_env(sandbox_home: str) -> dict[str, str]:
    env: dict[str, str] = {
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "RAYON_NUM_THREADS": "1",
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "HOME": sandbox_home,
    }
    if sys.platform == "win32":
        for key in ("SYSTEMROOT", "WINDIR"):
            value = os.environ.get(key)
            if value:
                env[key] = value
        env["USERPROFILE"] = sandbox_home
        env["APPDATA"] = str(Path(sandbox_home) / "AppData" / "Roaming")
        env["LOCALAPPDATA"] = str(Path(sandbox_home) / "AppData" / "Local")
    return env


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-finite numeric constant '{token}' is not allowed.")


def _parse_entrypoint_request(raw_bytes: bytes) -> dict[str, Any]:
    if len(raw_bytes) > MAX_ENTRYPOINT_REQUEST_BYTES:
        raise ValueError(
            f"Container request size ({len(raw_bytes)} bytes) exceeds limit of {MAX_ENTRYPOINT_REQUEST_BYTES} bytes."
        )
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Container request is not valid UTF-8: {exc}") from exc
    try:
        parsed = json.loads(text, parse_constant=_reject_non_finite_constant)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Container request is not valid JSON: {exc}") from exc

    if not isinstance(parsed, dict):
        raise ValueError("Container request must be a JSON object.")

    keys = frozenset(parsed.keys())
    missing = sorted(_ENTRYPOINT_REQUEST_KEYS - keys)
    extra = sorted(keys - _ENTRYPOINT_REQUEST_KEYS)
    if missing:
        raise ValueError(f"Container request missing required field(s): {', '.join(missing)}.")
    if extra:
        raise ValueError(f"Container request contains unexpected field(s): {', '.join(extra)}.")

    if parsed["schema_version"] != SANDBOX_CONTRACT_VERSION:
        raise ValueError(
            f"Unsupported request schema_version '{parsed['schema_version']}'; expected '{SANDBOX_CONTRACT_VERSION}'."
        )

    code = parsed["code"]
    if not isinstance(code, str) or not code.strip():
        raise ValueError("Field 'code' must be a non-empty string.")

    simulate = parsed["simulate"]
    if not isinstance(simulate, bool):
        raise ValueError("Field 'simulate' must be a boolean.")

    timeout_raw = parsed["timeout_seconds"]
    if isinstance(timeout_raw, bool) or not isinstance(timeout_raw, int | float):
        raise ValueError("Field 'timeout_seconds' must be a finite number.")
    timeout_seconds = float(timeout_raw)
    if not math.isfinite(timeout_seconds) or timeout_seconds <= 0.0 or timeout_seconds > DEFAULT_BUILD_TIMEOUT_SECONDS:
        raise ValueError(f"Field 'timeout_seconds' must be in (0, {DEFAULT_BUILD_TIMEOUT_SECONDS}].")

    max_qubits = parsed["max_qubits"]
    if isinstance(max_qubits, bool) or not isinstance(max_qubits, int) or not 1 <= max_qubits <= MAX_SIMULATOR_QUBITS:
        raise ValueError(f"Field 'max_qubits' must be an integer between 1 and {MAX_SIMULATOR_QUBITS}.")

    max_operations = parsed["max_operations"]
    if (
        isinstance(max_operations, bool)
        or not isinstance(max_operations, int)
        or not 1 <= max_operations <= MAX_CIRCUIT_OPERATIONS
    ):
        raise ValueError(f"Field 'max_operations' must be an integer between 1 and {MAX_CIRCUIT_OPERATIONS}.")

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
            raise ValueError("Fields 'shots', 'seed_simulator', and 'optimization_level' must be null in build mode.")

    return {
        "code": code,
        "simulate": simulate,
        "shots": shots,
        "seed_simulator": seed_simulator,
        "optimization_level": optimization_level,
        "timeout_seconds": timeout_seconds,
        "max_qubits": max_qubits,
        "max_operations": max_operations,
    }


def _failed_contract_json(error_type: str, message: str) -> str:
    runtime = build_sandbox_runtime_versions()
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
            "runtime": runtime.to_dict(),
            "error": {
                "error_type": error_type[:128] or "SandboxError",
                "message": _truncate_error_message(message),
            },
        }
    )
    return contract.to_json()


def execute_entrypoint_request(
    raw_bytes: bytes,
    *,
    verify_protections: bool = True,
    require_linux_limits: bool = True,
) -> str:
    """Validate and execute one sandbox request, emitting JSON-only contract output."""
    if verify_protections:
        _verify_container_runtime_protections()

    try:
        request = _parse_entrypoint_request(raw_bytes)
    except ValueError as exc:
        return _failed_contract_json("InvalidRequest", str(exc))

    code_str: str = request["code"]
    simulate: bool = request["simulate"]
    shots: int | None = request["shots"]
    seed_simulator: int | None = request["seed_simulator"]
    optimization_level: int | None = request["optimization_level"]
    timeout_seconds: float = request["timeout_seconds"]
    max_qubits: int = request["max_qubits"]
    max_operations: int = request["max_operations"]

    # Defense-in-depth AST validation inside the container as well as on the host.
    report = validate_code(code_str)
    if not report.is_valid:
        details = "; ".join(report.errors) if report.errors else "The circuit did not pass safety checks."
        return _failed_contract_json("ValidationError", f"This circuit did not pass checks. {details}")

    worker_payload: dict[str, Any] = {
        "code": code_str,
        "max_qubits": max_qubits,
        "max_operations": max_operations,
        "timeout_seconds": timeout_seconds,
        "linux_memory_headroom_bytes": LINUX_MEMORY_HEADROOM_BYTES,
        "require_linux_limits": require_linux_limits,
    }
    if simulate:
        worker_payload["simulate"] = True
        worker_payload["shots"] = shots
        worker_payload["seed_simulator"] = seed_simulator
        worker_payload["optimization_level"] = optimization_level

    payload_json = json.dumps(worker_payload)
    tmp_parent = "/tmp" if sys.platform.startswith("linux") else None  # noqa: S108

    build_start = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="quantumui-sandbox-home-", dir=tmp_parent) as sandbox_home:
        proc = subprocess.Popen(  # noqa: S603  # Fixed sys.executable + internal worker path, shell=False
            [sys.executable, "-I", str(WORKER_PATH)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=_build_worker_env(sandbox_home),
        )
        try:
            stdout, stderr = proc.communicate(input=payload_json, timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            return _failed_contract_json(
                "TimeoutError",
                f"Circuit construction timed out after {timeout_seconds:.1f}s and was terminated safely.",
            )
    total_elapsed_ms = (time.perf_counter() - build_start) * 1000.0

    if len(stdout.encode("utf-8")) > MAX_WORKER_STDOUT_BYTES:
        return _failed_contract_json("OutputLimit", "Circuit output exceeded the container sandbox size limit.")

    if not stdout.strip():
        if proc.returncode == PROTECTION_FAILURE_EXIT_CODE:
            raise SandboxProtectionError("Worker failed to apply required Linux resource limits.")
        if "MemoryError" in stderr or proc.returncode in (-9, 137):
            return _failed_contract_json(
                "MemoryError",
                "Circuit construction exceeded the container sandbox memory limit.",
            )
        return _failed_contract_json(
            "WorkerCrashed",
            "Circuit construction stopped unexpectedly in the container sandbox before returning a circuit.",
        )

    try:
        response: dict[str, Any] = json.loads(stdout)
    except json.JSONDecodeError:
        return _failed_contract_json("InvalidWorkerOutput", "Sandbox worker returned an invalid response payload.")

    if not isinstance(response, dict):
        return _failed_contract_json("InvalidWorkerOutput", "Sandbox worker returned an invalid response payload.")

    if proc.returncode == PROTECTION_FAILURE_EXIT_CODE or response.get("error_type") == "SandboxProtectionError":
        detail = str(response.get("error") or "Required Linux resource limits could not be applied or verified.")
        raise SandboxProtectionError(detail)

    if not response.get("ok"):
        raw_error = str(response.get("error") or "Circuit construction failed in the container sandbox.")
        error_type = str(response.get("error_type") or "SandboxExecutionError")
        return _failed_contract_json(error_type, map_sandbox_error_message(raw_error))

    # Deserialize QPY and reconstruct NoiseModel strictly INSIDE the container.
    qpy_b64 = response.get("qpy_b64")
    if not isinstance(qpy_b64, str) or not qpy_b64:
        return _failed_contract_json("InvalidWorkerOutput", "Sandbox worker did not return a serialized circuit.")

    try:
        qpy_bytes = base64.b64decode(qpy_b64, validate=True)
    except Exception as exc:
        return _failed_contract_json("QpyDecodeError", f"Could not deserialize validated QPY circuit: {exc}")

    if len(qpy_bytes) > MAX_WORKER_STDOUT_BYTES:
        return _failed_contract_json("OutputLimit", "Serialized circuit exceeded the container sandbox size limit.")

    try:
        circuits = qpy.load(io.BytesIO(qpy_bytes))
    except Exception as exc:
        return _failed_contract_json("QpyDecodeError", f"Could not deserialize validated QPY circuit: {exc}")

    if not circuits or len(circuits) != 1 or not isinstance(circuits[0], QuantumCircuit):
        return _failed_contract_json("QpyDecodeError", "Sandbox worker returned an empty or invalid QPY circuit.")

    qc = circuits[0]
    if qc.num_qubits < 1 or qc.num_qubits > max_qubits:
        return _failed_contract_json(
            "QubitLimit",
            f"Local simulator circuits must use between 1 and {max_qubits} qubits (this circuit uses {qc.num_qubits}).",
        )
    if qc.size() > max_operations:
        return _failed_contract_json(
            "OperationLimit",
            f"Local simulator circuits may contain at most {max_operations} operations (this circuit has {qc.size()}).",
        )

    noise_model: NoiseModel | None = None
    raw_noise = response.get("noise_model")
    if raw_noise is not None:
        try:
            noise_model = deserialize_noise_model(raw_noise)
        except Exception as exc:
            return _failed_contract_json("NoiseDecodeError", f"Could not deserialize validated NoiseModel: {exc}")

    circuit_view = build_circuit_view(qc)
    noise_meta = build_sandbox_noise_metadata(noise_model)
    runtime = build_sandbox_runtime_versions()

    if simulate:
        measured = response.get("measured")
        counts = response.get("counts")
        circuit_depth = response.get("circuit_depth")
        transpiled_depth = response.get("transpiled_depth")
        elapsed_ms = response.get("elapsed_ms")
        expected_shots = shots if measured is True else None
    else:
        measured = circuit_view.measured
        counts = {}
        circuit_depth = qc.depth()
        transpiled_depth = 0
        elapsed_ms = total_elapsed_ms
        expected_shots = None

    try:
        contract = validate_execution_contract(
            {
                "schema_version": SANDBOX_CONTRACT_VERSION,
                "ok": True,
                "circuit_view": circuit_view.to_dict(),
                "measured": measured,
                "counts": counts,
                "circuit_depth": circuit_depth,
                "transpiled_depth": transpiled_depth,
                "elapsed_ms": elapsed_ms,
                "noise_metadata": noise_meta.to_dict(),
                "runtime": runtime.to_dict(),
                "error": None,
            },
            shots=expected_shots,
            max_qubits=max_qubits,
            max_operations=max_operations,
        )
    except SandboxContractError as exc:
        return _failed_contract_json("ContractValidationError", str(exc))

    return contract.to_json()


def _read_bounded_stdin(max_bytes: int = MAX_ENTRYPOINT_REQUEST_BYTES) -> bytes:
    data = sys.stdin.buffer.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"Container request exceeds limit of {max_bytes} bytes.")
    return data


def main() -> int:
    try:
        _verify_container_runtime_protections()
    except SandboxProtectionError as exc:
        sys.stderr.write(f"SandboxProtectionError: {exc}\n")
        sys.stderr.flush()
        return PROTECTION_FAILURE_EXIT_CODE

    try:
        raw_input = _read_bounded_stdin()
    except ValueError as exc:
        sys.stdout.write(_failed_contract_json("InvalidRequest", str(exc)))
        sys.stdout.flush()
        return 0

    try:
        output_json = execute_entrypoint_request(
            raw_input,
            verify_protections=False,
            require_linux_limits=True,
        )
    except SandboxProtectionError as exc:
        sys.stderr.write(f"SandboxProtectionError: {exc}\n")
        sys.stderr.flush()
        return PROTECTION_FAILURE_EXIT_CODE

    sys.stdout.write(output_json)
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
