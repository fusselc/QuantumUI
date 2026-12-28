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
import time
from pathlib import Path
from typing import Any

# Ensure `backend/` is importable under `python -I` (isolated mode excludes cwd).
_BACKEND_DIR = str(Path(__file__).resolve().parents[2])
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from app.services.sandbox_policy import (  # noqa: E402
    DEFAULT_BUILD_TIMEOUT_SECONDS,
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


def _apply_posix_resource_limits(
    timeout_seconds: float,
    linux_headroom_bytes: int,
    *,
    require_linux_limits: bool = False,
) -> None:
    """Apply OS-supported POSIX resource limits after Qiskit imports complete.

    - Linux: enforces RLIMIT_CPU and RLIMIT_AS (current VmSize + headroom).
    - macOS: enforces RLIMIT_CPU (RLIMIT_AS is not enforced reliably by macOS Mach VM).
    - Windows: memory cap is enforced externally by the parent via a Win32 Job Object.
    - When `require_linux_limits=True` (container mode), fails closed with RuntimeError
      if not running on Linux, if /proc/self/status VmSize cannot be read, or if either
      RLIMIT_CPU or RLIMIT_AS cannot be applied and verified via getrlimit().
    """
    if sys.platform == "win32":
        if require_linux_limits:
            raise RuntimeError("Container sandbox mode requires Linux POSIX resource limits (RLIMIT_CPU/RLIMIT_AS).")
        return

    if require_linux_limits and not sys.platform.startswith("linux"):
        raise RuntimeError("Container sandbox mode requires Linux POSIX resource limits (RLIMIT_CPU/RLIMIT_AS).")

    import resource

    cpu_seconds = max(1, int(_stdlib_math.ceil(timeout_seconds)))
    try:
        soft_cpu, hard_cpu = resource.getrlimit(resource.RLIMIT_CPU)
        new_cpu = cpu_seconds if hard_cpu == resource.RLIM_INFINITY else min(cpu_seconds, hard_cpu)
        resource.setrlimit(resource.RLIMIT_CPU, (new_cpu, new_cpu))
        if require_linux_limits:
            applied_soft_cpu, applied_hard_cpu = resource.getrlimit(resource.RLIMIT_CPU)
            if (
                applied_soft_cpu == resource.RLIM_INFINITY
                or applied_hard_cpu == resource.RLIM_INFINITY
                or applied_soft_cpu <= 0
                or applied_soft_cpu > new_cpu
                or applied_hard_cpu != applied_soft_cpu
            ):
                raise RuntimeError("Failed to verify applied RLIMIT_CPU in container sandbox.")
    except (OSError, ValueError) as exc:
        if require_linux_limits:
            raise RuntimeError(f"Failed to apply RLIMIT_CPU in container sandbox: {exc}") from exc

    if sys.platform.startswith("linux"):
        vmsize = _read_linux_vmsize_bytes()
        if require_linux_limits and (vmsize is None or vmsize <= 0):
            raise RuntimeError("Could not read process VmSize from /proc/self/status in container sandbox.")
        target_as = max(LINUX_MEMORY_MIN_BYTES, (vmsize or 0) + linux_headroom_bytes)
        try:
            _soft_as, hard_as = resource.getrlimit(resource.RLIMIT_AS)
            if hard_as != resource.RLIM_INFINITY:
                target_as = min(target_as, hard_as)
            resource.setrlimit(resource.RLIMIT_AS, (target_as, target_as))
            if require_linux_limits:
                applied_soft_as, applied_hard_as = resource.getrlimit(resource.RLIMIT_AS)
                if (
                    applied_soft_as == resource.RLIM_INFINITY
                    or applied_hard_as == resource.RLIM_INFINITY
                    or applied_soft_as <= 0
                    or applied_soft_as > target_as
                    or applied_hard_as != applied_soft_as
                ):
                    raise RuntimeError("Failed to verify applied RLIMIT_AS in container sandbox.")
        except (OSError, ValueError) as exc:
            if require_linux_limits:
                raise RuntimeError(f"Failed to apply RLIMIT_AS in container sandbox: {exc}") from exc


def _emit(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload))
    sys.stdout.flush()


def _instruction_signature(qc: Any) -> tuple[tuple[str, int, int], ...]:
    """Structural signature of a circuit's instructions used for decompose fixpoint checks."""
    return tuple(
        (instruction.operation.name, len(instruction.qubits), len(instruction.clbits)) for instruction in qc.data
    )


def _require_int_in_range(value: Any, *, name: str, minimum: int, maximum: int) -> int:
    """Validate a simulate-payload integer field against schema bounds (bool is not an int here)."""
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ValueError(f"Invalid {name} in sandbox request.")
    return value


def main() -> int:
    try:
        raw_input = sys.stdin.read()
        request = json.loads(raw_input)
        code_str = str(request["code"])
        max_qubits = int(request.get("max_qubits", MAX_SIMULATOR_QUBITS))
        max_operations = int(request.get("max_operations", MAX_CIRCUIT_OPERATIONS))
        timeout_seconds = float(request.get("timeout_seconds", DEFAULT_BUILD_TIMEOUT_SECONDS))
        linux_headroom = int(request.get("linux_memory_headroom_bytes", LINUX_MEMORY_HEADROOM_BYTES))
        simulate = request.get("simulate", False)
        if not isinstance(simulate, bool):
            raise ValueError("Invalid simulate flag in sandbox request.")
        require_linux_limits = request.get("require_linux_limits", False)
        if not isinstance(require_linux_limits, bool):
            raise ValueError("Invalid require_linux_limits flag in sandbox request.")
        shots: int | None = None
        seed_simulator: int | None = None
        optimization_level: int | None = None
        if simulate:
            # Bounds mirror schemas.ExecutionConfig / TranspilerSettings exactly.
            shots = _require_int_in_range(request.get("shots"), name="shots", minimum=1, maximum=100000)
            seed_raw = request.get("seed_simulator")
            if seed_raw is not None:
                seed_simulator = _require_int_in_range(seed_raw, name="seed_simulator", minimum=0, maximum=2147483647)
            optimization_level = _require_int_in_range(
                request.get("optimization_level"), name="optimization_level", minimum=0, maximum=3
            )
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

    transpile_fn: Any = None
    aer_simulator_cls: Any = None
    deserialize_noise_fn: Any = None
    if simulate:
        # Prime transpiler/Aer lazy loading BEFORE POSIX limits and the audit
        # tripwire (U3b Unit 3 spike gate): post-tripwire transpile otherwise
        # fails plugin loading and Aer may lazy-load on first run. This mirrors
        # the scipy pre-import above; user code still runs only after
        # _install_audit_tripwire(). Build-only mode skips priming entirely.
        import scipy.linalg  # noqa: F401
        from qiskit import transpile as _transpile
        from qiskit_aer import AerSimulator as _AerSimulator
        from qiskit_aer.noise import NoiseModel as _PrimeNoiseModel
        from qiskit_aer.noise import depolarizing_error as _prime_depolarizing_error

        from app.services.noise_serialization import deserialize_noise_model as _deserialize_noise_model

        transpile_fn = _transpile
        aer_simulator_cls = _AerSimulator
        deserialize_noise_fn = _deserialize_noise_model

        _prime_qc = QuantumCircuit(1, 1)
        _prime_qc.h(0)
        _prime_qc.measure(0, 0)
        transpile_fn(_prime_qc, aer_simulator_cls(), optimization_level=0)
        if optimization_level != 0:
            transpile_fn(_prime_qc, aer_simulator_cls(), optimization_level=optimization_level)
        aer_simulator_cls(seed_simulator=0).run(_prime_qc, shots=1).result().get_counts()
        _prime_noise_model = _PrimeNoiseModel()
        _prime_noise_model.add_all_qubit_quantum_error(_prime_depolarizing_error(0.02, 1), ["h"])
        aer_simulator_cls(noise_model=_prime_noise_model, seed_simulator=0).run(
            _prime_qc, shots=8
        ).result().get_counts()

    exports = load_allowed_symbol_exports(include_noise=include_noise, max_qubits=max_qubits)
    safe_builtins = build_safe_builtins(exports)

    try:
        _apply_posix_resource_limits(
            timeout_seconds=timeout_seconds,
            linux_headroom_bytes=linux_headroom,
            require_linux_limits=require_linux_limits,
        )
    except RuntimeError as exc:
        _emit({"ok": False, "error_type": "SandboxProtectionError", "error": str(exc)})
        return 2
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

    simulation_payload: dict[str, Any] = {}
    if simulate and shots is not None and optimization_level is not None:
        # Simulate mode (Unit 3): replicate the parent ExecutionService rules
        # exactly, in-child. The ORIGINAL qc is run (transpile is only for
        # transpiled_depth), preserving seeded counts/depths pinned in Unit 1.
        noise_enabled = raw_noise_model is not None and not raw_noise_model.is_ideal()
        circuit_depth = qc.depth()
        measured = any(instruction.operation.name == "measure" for instruction in qc.data)
        opt_level = 0 if noise_enabled else optimization_level
        try:
            transpiled_depth = transpile_fn(qc, aer_simulator_cls(), optimization_level=opt_level).depth()
        except Exception as exc:
            _emit(
                {
                    "ok": False,
                    "error_type": exc.__class__.__name__,
                    "error": f"The local simulator could not run this circuit. {exc.__class__.__name__}: {exc}",
                }
            )
            return 0

        sim_counts: dict[str, int] = {}
        sim_elapsed_ms = 0.0
        if measured and qc.num_clbits > 0:
            try:
                sim_kwargs: dict[str, Any] = {}
                if noise_enabled:
                    sim_kwargs["noise_model"] = deserialize_noise_fn(serialized_noise)
                if seed_simulator is not None:
                    sim_kwargs["seed_simulator"] = seed_simulator
                sim_start = time.perf_counter()
                sim_job = aer_simulator_cls(**sim_kwargs).run(qc, shots=shots)
                raw_sim_counts = sim_job.result().get_counts()
                sim_elapsed_ms = (time.perf_counter() - sim_start) * 1000.0
                sim_counts = {str(bitstring): int(count) for bitstring, count in raw_sim_counts.items()}
            except Exception as exc:
                _emit(
                    {
                        "ok": False,
                        "error_type": exc.__class__.__name__,
                        "error": f"The local simulator could not run this circuit. {exc.__class__.__name__}: {exc}",
                    }
                )
                return 0

        simulation_payload = {
            "counts": sim_counts,
            "circuit_depth": circuit_depth,
            "transpiled_depth": transpiled_depth,
            "elapsed_ms": sim_elapsed_ms,
            "measured": measured,
        }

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

    _emit({"ok": True, "qpy_b64": qpy_b64, "noise_model": serialized_noise, **simulation_payload})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
