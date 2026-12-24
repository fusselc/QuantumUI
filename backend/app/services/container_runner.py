"""Fail-closed client for the host-managed Option C container sandbox broker.

Uses Python 3.11 standard library only:
- Reads trusted server-side configuration (`QUANTUMUI_SANDBOX_MODE`,
  `QUANTUMUI_SANDBOX_BROKER_SOCKET`). Default mode remains `"local"` so zero-Docker
  local development is unchanged.
- Connects ONLY to a restricted local Unix-domain socket (`AF_UNIX`) when mode is
  `"container"`, guarding against missing `AF_UNIX` (e.g. Windows Python 3.11) and
  world-writable socket permissions.
- Streams responses incrementally and aborts during receipt the moment bytes exceed
  `MAX_SANDBOX_PAYLOAD_BYTES` (10 MiB).
- Strictly validates the broker envelope and inner `SandboxExecutionContract`.
- Raises `SandboxUnavailableError` (mapped to HTTP 503 in `main.py`) whenever the
  broker, runtime, image, protections, or contract payload are unavailable or invalid —
  NEVER silently falling back to local subprocess execution.
"""

from __future__ import annotations

import json
import os
import socket
import stat
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from app.services.sandbox_contract import (
    MAX_SANDBOX_PAYLOAD_BYTES,
    SandboxCircuitView,
    SandboxContractError,
    SandboxExecutionContract,
    validate_execution_contract,
)
from app.services.sandbox_policy import (
    DEFAULT_BUILD_TIMEOUT_SECONDS,
    MAX_CIRCUIT_OPERATIONS,
    MAX_SIMULATOR_QUBITS,
)
from app.services.sandbox_runner import SandboxExecutionError, SandboxTimeoutError

BROKER_PROTOCOL_VERSION = "1.0.0"
DEFAULT_SANDBOX_MODE: Literal["local", "container"] = "local"
DEFAULT_BROKER_SOCKET_PATH = "/run/quantumui-sandbox/broker.sock"
MAX_UNIX_SOCKET_PATH_BYTES = 100

_BROKER_ENVELOPE_KEYS = frozenset({"protocol_version", "status", "contract", "broker_error"})
_BROKER_ERROR_KEYS = frozenset({"code", "message"})


class SandboxUnavailableError(RuntimeError):
    """Raised when container sandbox mode is configured but unavailable or unverified."""


@dataclass(frozen=True)
class SandboxConfig:
    """Trusted server-side sandbox configuration (never set from client API payloads)."""

    mode: Literal["local", "container"]
    broker_socket: str
    timeout_seconds: float = DEFAULT_BUILD_TIMEOUT_SECONDS


def load_sandbox_config() -> SandboxConfig:
    """Read and strictly validate server-side sandbox mode and broker socket path."""
    raw_mode = os.getenv("QUANTUMUI_SANDBOX_MODE", DEFAULT_SANDBOX_MODE).strip().lower()
    if not raw_mode:
        raw_mode = DEFAULT_SANDBOX_MODE

    if raw_mode == "local":
        mode: Literal["local", "container"] = "local"
    elif raw_mode == "container":
        mode = "container"
    else:
        raise SandboxUnavailableError(f"Invalid QUANTUMUI_SANDBOX_MODE='{raw_mode}'; expected 'local' or 'container'.")

    broker_socket = os.getenv("QUANTUMUI_SANDBOX_BROKER_SOCKET", DEFAULT_BROKER_SOCKET_PATH).strip()
    if mode == "container":
        if not broker_socket or not broker_socket.startswith("/"):
            raise SandboxUnavailableError(
                "QUANTUMUI_SANDBOX_BROKER_SOCKET must be an absolute POSIX socket path in container mode."
            )
        if len(broker_socket.encode("utf-8")) > MAX_UNIX_SOCKET_PATH_BYTES:
            raise SandboxUnavailableError(
                f"QUANTUMUI_SANDBOX_BROKER_SOCKET exceeds the {MAX_UNIX_SOCKET_PATH_BYTES}-byte AF_UNIX path limit."
            )

    return SandboxConfig(
        mode=mode,
        broker_socket=broker_socket or DEFAULT_BROKER_SOCKET_PATH,
        timeout_seconds=DEFAULT_BUILD_TIMEOUT_SECONDS,
    )


def _validate_unix_socket_stat(st: os.stat_result, socket_path: str) -> None:
    if not stat.S_ISSOCK(st.st_mode):
        raise SandboxUnavailableError(f"Container sandbox broker path '{socket_path}' is not a Unix-domain socket.")
    if st.st_mode & stat.S_IWOTH:
        raise SandboxUnavailableError(
            f"Refusing to connect to world-writable container sandbox broker socket '{socket_path}'."
        )


def _connect_unix_socket(socket_path: str, timeout_seconds: float) -> socket.socket:
    af_unix: int | None = getattr(socket, "AF_UNIX", None)
    if af_unix is None:
        raise SandboxUnavailableError(
            "Container sandbox broker Unix-domain sockets require a POSIX host "
            "(AF_UNIX is unavailable on this platform)."
        )

    try:
        st = os.stat(socket_path)
    except OSError as exc:
        raise SandboxUnavailableError(f"Container sandbox broker socket '{socket_path}' is unavailable: {exc}") from exc

    _validate_unix_socket_stat(st, socket_path)

    sock = socket.socket(af_unix, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout_seconds)
        sock.connect(socket_path)
    except OSError as exc:
        sock.close()
        raise SandboxUnavailableError(
            f"Could not connect to container sandbox broker at '{socket_path}': {exc}"
        ) from exc
    return sock


def _default_connect_fn(socket_path: str) -> Callable[[float], socket.socket]:
    return lambda timeout_seconds: _connect_unix_socket(socket_path, timeout_seconds)


def _read_bounded_stream(
    sock: socket.socket,
    *,
    max_bytes: int = MAX_SANDBOX_PAYLOAD_BYTES,
    chunk_size: int = 65_536,
) -> bytes:
    """Incrementally read from `sock`, failing immediately during receipt if > max_bytes."""
    chunks: list[bytes] = []
    total = 0
    while True:
        remaining = (max_bytes + 1) - total
        try:
            chunk = sock.recv(min(chunk_size, remaining))
        except TimeoutError as exc:
            raise SandboxUnavailableError("Timed out waiting for container sandbox broker response.") from exc
        except OSError as exc:
            raise SandboxUnavailableError(f"Error reading from container sandbox broker: {exc}") from exc
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise SandboxUnavailableError(
                f"Container sandbox response exceeded the {max_bytes}-byte limit while reading."
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _reject_non_finite_constant(token: str) -> Any:
    raise SandboxUnavailableError(f"Container sandbox broker emitted non-finite JSON constant '{token}'.")


def _parse_broker_envelope(raw_bytes: bytes) -> dict[str, Any]:
    if not raw_bytes:
        raise SandboxUnavailableError("Container sandbox broker closed the connection without a response.")
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SandboxUnavailableError(f"Container sandbox broker response is not valid UTF-8: {exc}") from exc
    try:
        parsed = json.loads(text, parse_constant=_reject_non_finite_constant)
    except json.JSONDecodeError as exc:
        raise SandboxUnavailableError(f"Container sandbox broker returned invalid or incomplete JSON: {exc}") from exc

    if not isinstance(parsed, dict):
        raise SandboxUnavailableError("Container sandbox broker response must be a JSON object.")

    keys = frozenset(parsed.keys())
    if keys != _BROKER_ENVELOPE_KEYS:
        raise SandboxUnavailableError(
            "Container sandbox broker response envelope does not match the fixed protocol schema."
        )
    if parsed["protocol_version"] != BROKER_PROTOCOL_VERSION:
        raise SandboxUnavailableError(f"Unsupported broker protocol_version '{parsed['protocol_version']}'.")
    return parsed


def run_contract_in_container(
    code_str: str,
    *,
    simulate: bool,
    shots: int | None = None,
    seed_simulator: int | None = None,
    optimization_level: int | None = None,
    timeout_seconds: float = DEFAULT_BUILD_TIMEOUT_SECONDS,
    connect_fn: Callable[[float], socket.socket] | None = None,
) -> SandboxExecutionContract:
    """Send a fixed-schema execution request to the host broker and validate the returned contract."""
    if connect_fn is None:
        cfg = load_sandbox_config()
        connector = _default_connect_fn(cfg.broker_socket)
    else:
        connector = connect_fn

    request_bytes = json.dumps(
        {
            "protocol_version": BROKER_PROTOCOL_VERSION,
            "code": code_str,
            "simulate": simulate,
            "shots": shots if simulate else None,
            "seed_simulator": seed_simulator if simulate else None,
            "optimization_level": optimization_level if simulate else None,
        },
        allow_nan=False,
    ).encode("utf-8")

    # Allow slight headroom over container timeout so the broker can return its clean timeout contract.
    socket_timeout = max(timeout_seconds + 5.0, 5.0)
    sock = connector(socket_timeout)
    try:
        sock.settimeout(socket_timeout)
        try:
            sock.sendall(request_bytes)
            sock.shutdown(socket.SHUT_WR)
        except OSError as exc:
            raise SandboxUnavailableError(f"Failed sending request to container sandbox broker: {exc}") from exc
        raw_response = _read_bounded_stream(sock, max_bytes=MAX_SANDBOX_PAYLOAD_BYTES)
    finally:
        try:
            sock.close()
        except OSError:
            pass

    envelope = _parse_broker_envelope(raw_response)
    status = envelope["status"]
    if status == "unavailable":
        err = envelope["broker_error"]
        if not isinstance(err, dict) or frozenset(err.keys()) != _BROKER_ERROR_KEYS:
            raise SandboxUnavailableError("Container sandbox broker reported an unavailable service error.")
        message = str(err.get("message") or "Container sandbox service is unavailable.")
        raise SandboxUnavailableError(message)

    if status != "completed" or envelope["broker_error"] is not None:
        raise SandboxUnavailableError(f"Container sandbox broker returned unexpected status '{status}'.")

    expected_shots = shots if simulate else None
    try:
        return validate_execution_contract(
            envelope["contract"],
            shots=expected_shots,
            max_qubits=MAX_SIMULATOR_QUBITS,
            max_operations=MAX_CIRCUIT_OPERATIONS,
        )
    except SandboxContractError as exc:
        raise SandboxUnavailableError(f"Container sandbox returned an invalid execution contract: {exc}") from exc


def run_circuit_view_in_container(
    code_str: str,
    *,
    timeout_seconds: float = DEFAULT_BUILD_TIMEOUT_SECONDS,
    connect_fn: Callable[[float], socket.socket] | None = None,
) -> SandboxCircuitView:
    """Build a JSON-only circuit view inside a disposable container (zero QPY on host)."""
    contract = run_contract_in_container(
        code_str,
        simulate=False,
        timeout_seconds=timeout_seconds,
        connect_fn=connect_fn,
    )
    if not contract.ok:
        error = contract.error
        if error is not None and error.error_type == "TimeoutError":
            raise SandboxTimeoutError(error.message)
        raise SandboxExecutionError(
            error.message if error is not None else "Circuit build failed in container sandbox."
        )
    if contract.circuit_view is None:
        raise SandboxUnavailableError("Container sandbox omitted circuit_view on a successful contract.")
    return contract.circuit_view


def run_simulation_in_container(
    code_str: str,
    *,
    shots: int,
    seed_simulator: int | None,
    optimization_level: int,
    timeout_seconds: float = DEFAULT_BUILD_TIMEOUT_SECONDS,
    connect_fn: Callable[[float], socket.socket] | None = None,
) -> SandboxExecutionContract:
    """Build and simulate a circuit inside a disposable container, returning the validated contract."""
    contract = run_contract_in_container(
        code_str,
        simulate=True,
        shots=shots,
        seed_simulator=seed_simulator,
        optimization_level=optimization_level,
        timeout_seconds=timeout_seconds,
        connect_fn=connect_fn,
    )
    if not contract.ok:
        error = contract.error
        if error is not None and error.error_type == "TimeoutError":
            raise SandboxTimeoutError(error.message)
        raise SandboxExecutionError(
            error.message if error is not None else "Circuit simulation failed in container sandbox."
        )
    return contract
