"""Short-lived child worker that builds validated Qiskit circuits in isolation.

Invoked as `python -I <path/to/sandbox_worker.py>` with a scrubbed environment.
Returns only validated data over stdout JSON (base64 QPY bytes + pure-JSON NoiseModel).

Security model (defense-in-depth for local mode only):
- Process/env isolation and OS resource caps are enforced around this child process.
- The `sys.addaudithook` tripwire installed below is a defense-in-depth tripwire for
  Python-level file/network/subprocess/ctypes events, NOT a complete security boundary
  (native C extensions or already-open descriptors can bypass Python audit hooks).
- Hosted multi-tenant deployments require OS/container isolation (DEC-008 Option C).
"""

from __future__ import annotations

import base64
import io
import json
import math as _stdlib_math
import sys
from pathlib import Path
from typing import Any

# Ensure `backend/` is importable under `python -I` (isolated mode excludes cwd).
_BACKEND_DIR = str(Path(__file__).resolve().parents[2])
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from app.services.sandbox_policy import (  # noqa: E402
    LINUX_MEMORY_HEADROOM_BYTES,
    LINUX_MEMORY_MIN_BYTES,
    MAX_CIRCUIT_OPERATIONS,
    MAX_SIMULATOR_QUBITS,
    build_safe_builtins,
    load_allowed_symbol_exports,
)

_BLOCKED_AUDIT_PREFIXES: tuple[str, ...] = (
    "open",
    "socket.",
    "subprocess.",
    "os.system",
    "os.popen",
    "os.posix_spawn",
    "os.fork",
    "ctypes.",
    "urllib.",
    "http.client.",
    "webbrowser.open",
)


def _install_audit_tripwire() -> None:
    """Install a PEP 578 audit hook blocking file/network/subprocess/ctypes events.

    IMPORTANT: This hook is a defense-in-depth tripwire only, NOT a security boundary.
    It runs after trusted Qiskit/Aer imports complete so legitimate circuit building
    triggers zero blocked audit events.
    """

    def _tripwire(event: str, _args: tuple[Any, ...]) -> None:
        if event == "open" or event.startswith(_BLOCKED_AUDIT_PREFIXES):
            raise PermissionError(f"Sandbox audit tripwire blocked restricted runtime event '{event}'.")

    sys.addaudithook(_tripwire)


def _read_linux_vmsize_bytes() -> int | None:
    status_path = Path("/proc/self/status")
    if not status_path.exists():
        return None
    try:
        for line in status_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("VmSize:"):
                parts = line.split()
                if len(parts) >= 2:
                    return int(parts[1]) * 1024
    except (OSError, ValueError):
        return None
    return None


def _apply_posix_resource_limits(timeout_seconds: float, linux_headroom_bytes: int) -> None:
    """Apply OS-supported POSIX resource limits after Qiskit imports complete.

    - Linux: enforces RLIMIT_CPU and RLIMIT_AS (current VmSize + headroom).
    - macOS: enforces RLIMIT_CPU (RLIMIT_AS is not enforced reliably by macOS Mach VM).
    - Windows: memory cap is enforced externally by the parent via a Win32 Job Object.
    """
    if sys.platform == "win32":
        return

    import resource

    cpu_seconds = max(1, int(_stdlib_math.ceil(timeout_seconds)))
    try:
        soft_cpu, hard_cpu = resource.getrlimit(resource.RLIMIT_CPU)
        new_cpu = cpu_seconds if hard_cpu == resource.RLIM_INFINITY else min(cpu_seconds, hard_cpu)
        resource.setrlimit(resource.RLIMIT_CPU, (new_cpu, new_cpu))
    except (OSError, ValueError):
        pass

    if sys.platform.startswith("linux"):
        vmsize = _read_linux_vmsize_bytes() or 0
        target_as = max(LINUX_MEMORY_MIN_BYTES, vmsize + linux_headroom_bytes)
        try:
            _soft_as, hard_as = resource.getrlimit(resource.RLIMIT_AS)
            if hard_as != resource.RLIM_INFINITY:
                target_as = min(target_as, hard_as)
            resource.setrlimit(resource.RLIMIT_AS, (target_as, target_as))
        except (OSError, ValueError):
            pass


def _emit(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload))
    sys.stdout.flush()


def _instruction_signature(qc: Any) -> tuple[tuple[str, int, int], ...]:
    """Structural signature of a circuit's instructions used for decompose fixpoint checks."""
    return tuple(
        (instruction.operation.name, len(instruction.qubits), len(instruction.clbits)) for instruction in qc.data
    )


def main() -> int:
    try:
        raw_input = sys.stdin.read()
        request = json.loads(raw_input)
        code_str = str(request["code"])
        max_qubits = int(request.get("max_qubits", MAX_SIMULATOR_QUBITS))
        max_operations = int(request.get("max_operations", MAX_CIRCUIT_OPERATIONS))
        timeout_seconds = float(request.get("timeout_seconds", 5.0))
        linux_headroom = int(request.get("linux_memory_headroom_bytes", LINUX_MEMORY_HEADROOM_BYTES))
    except Exception as exc:
        _emit({"ok": False, "error_type": "InvalidRequest", "error": f"Invalid sandbox worker request: {exc}"})
        return 1

    # Pre-import trusted Qiskit/Aer dependencies BEFORE applying POSIX memory limits and arming the audit tripwire.
    include_noise = "qiskit_aer" in code_str or "NoiseModel" in code_str
    from qiskit import QuantumCircuit, qpy

    noise_model_cls: Any = None
    serialize_noise_fn: Any = None
    if include_noise:
        # Pre-import scipy.linalg so lazy Kraus composition never triggers `open` after the audit tripwire is armed.
        import scipy.linalg  # type: ignore[import-untyped]  # noqa: F401
        from qiskit_aer.noise import NoiseModel as _NoiseModel

        from app.services.noise_serialization import serialize_noise_model as _serialize_noise_model

        noise_model_cls = _NoiseModel
        serialize_noise_fn = _serialize_noise_model

    exports = load_allowed_symbol_exports(include_noise=include_noise, max_qubits=max_qubits)
    safe_builtins = build_safe_builtins(exports)

    _apply_posix_resource_limits(timeout_seconds=timeout_seconds, linux_headroom_bytes=linux_headroom)
    _install_audit_tripwire()

    namespace: dict[str, Any] = {"__builtins__": safe_builtins}
    try:
        exec(code_str, namespace, namespace)  # noqa: S102  # Isolated scrubbed-env child process with closed symbol proxies
    except MemoryError:
        _emit(
            {
                "ok": False,
                "error_type": "MemoryError",
                "error": "Circuit construction exceeded the local sandbox memory limit.",
            }
        )
        return 0
    except PermissionError as exc:
        _emit({"ok": False, "error_type": "PermissionError", "error": str(exc)})
        return 0
    except ImportError as exc:
        _emit({"ok": False, "error_type": "ImportError", "error": str(exc)})
        return 0
    except Exception as exc:
        _emit(
            {
                "ok": False,
                "error_type": exc.__class__.__name__,
                "error": f"The local simulator could not build this circuit. {exc.__class__.__name__}: {exc}",
            }
        )
        return 0

    qc = namespace.get("qc")
    if not isinstance(qc, QuantumCircuit):
        _emit(
            {
                "ok": False,
                "error_type": "CircuitMissing",
                "error": (
                    "This code did not create a variable named qc that is a Qiskit QuantumCircuit. "
                    "Assign the circuit to qc, then try again."
                ),
            }
        )
        return 0

    if qc.num_qubits < 1 or qc.num_qubits > max_qubits:
        _emit(
            {
                "ok": False,
                "error_type": "QubitLimit",
                "error": (
                    f"Local simulator circuits must use between 1 and {max_qubits} qubits "
                    f"(this circuit uses {qc.num_qubits})."
                ),
            }
        )
        return 0

    if qc.size() > max_operations:
        _emit(
            {
                "ok": False,
                "error_type": "OperationLimit",
                "error": (
                    f"Local simulator circuits may contain at most {max_operations} operations "
                    f"(this circuit has {qc.size()})."
                ),
            }
        )
        return 0

    # Expanded-size gate: the top-level qc.size() check above misses gates whose
    # definitions expand to many elementary operations (e.g. a subcircuit appended
    # as a single instruction, or nested repeat() gates). Repeatedly decompose in
    # this child and reject once the expanded size exceeds the cap, checking after
    # every pass so materialization stays bounded near the cap. A transpile-based
    # count was spiked first, but transpile(..., AerSimulator(), ...) after the
    # audit tripwire is armed fails in-child (transpiler plugin loading is blocked
    # by the tripwire), so this decompose-based count ships instead; decomposing
    # also handles unbound Parameter circuits on the build-only path. The tripwire
    # itself is unchanged and was armed before user code ran above.
    try:
        expanded_qc = qc
        while True:
            decomposed_qc = expanded_qc.decompose()
            if decomposed_qc.size() > max_operations:
                _emit(
                    {
                        "ok": False,
                        "error_type": "OperationLimit",
                        "error": (
                            f"Local simulator circuits may contain at most {max_operations} operations "
                            f"(this circuit expands to more than {max_operations} operations)."
                        ),
                    }
                )
                return 0
            if _instruction_signature(decomposed_qc) == _instruction_signature(expanded_qc):
                break
            expanded_qc = decomposed_qc
    except Exception as exc:
        _emit(
            {
                "ok": False,
                "error_type": "OperationLimit",
                "error": (
                    f"Local simulator circuits may contain at most {max_operations} operations "
                    f"(this circuit's expanded operations could not be counted safely: "
                    f"{exc.__class__.__name__})."
                ),
            }
        )
        return 0

    raw_noise_model = namespace.get("noise_model")
    serialized_noise: dict[str, Any] | None = None
    if raw_noise_model is not None:
        if noise_model_cls is None or not isinstance(raw_noise_model, noise_model_cls):
            _emit(
                {
                    "ok": False,
                    "error_type": "InvalidNoiseModel",
                    "error": "If you define noise_model, it must be a Qiskit Aer NoiseModel instance.",
                }
            )
            return 0
        try:
            serialized_noise = serialize_noise_fn(raw_noise_model)
        except Exception as exc:
            _emit(
                {
                    "ok": False,
                    "error_type": "NoiseSerializationError",
                    "error": f"Could not serialize NoiseModel safely: {exc}",
                }
            )
            return 0

    try:
        qpy_buf = io.BytesIO()
        qpy.dump(qc, qpy_buf)
        qpy_b64 = base64.b64encode(qpy_buf.getvalue()).decode("ascii")
    except Exception as exc:
        _emit(
            {
                "ok": False,
                "error_type": "QpySerializationError",
                "error": f"Could not serialize QuantumCircuit safely: {exc}",
            }
        )
        return 0

    _emit({"ok": True, "qpy_b64": qpy_b64, "noise_model": serialized_noise})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
