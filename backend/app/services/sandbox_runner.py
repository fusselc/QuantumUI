"""Parent-side subprocess runner for isolated local circuit construction.

Defense-in-depth for local single-user mode only (DEC-008):
- Spawns a short-lived `python -I` child process with a scrubbed environment (no inherited
  app env vars or secrets).
- Enforces a hard wall-clock timeout (10s default) on all platforms.
- Enforces OS memory caps where supported:
  * Windows: Win32 Job Object (`JOB_OBJECT_LIMIT_PROCESS_MEMORY = 512 MiB` + kill-on-close)
  * Linux: `RLIMIT_AS` (post-import VmSize + 384 MiB headroom) + `RLIMIT_CPU` inside worker
  * macOS: `RLIMIT_CPU` inside worker (Mach VM does not reliably enforce `RLIMIT_AS`)
- Accepts only validated QPY bytes and pure-JSON NoiseModel data back from the child.
- Hosted multi-tenant deployments require OS/container isolation (Option C in DEC-008).
"""

from __future__ import annotations

import base64
import ctypes
import io
import json
import math
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from qiskit import QuantumCircuit, qpy
from qiskit_aer.noise import NoiseModel

from app.services.noise_serialization import deserialize_noise_model
from app.services.sandbox_policy import (
    DEFAULT_BUILD_TIMEOUT_SECONDS,
    LINUX_MEMORY_HEADROOM_BYTES,
    MAX_CIRCUIT_OPERATIONS,
    MAX_SIMULATOR_QUBITS,
    MAX_WORKER_STDOUT_BYTES,
    WINDOWS_MEMORY_LIMIT_BYTES,
)

WORKER_PATH = Path(__file__).resolve().with_name("sandbox_worker.py")

PLATFORM_LIMITS: dict[str, dict[str, str]] = {
    "win32": {
        "wall_clock_timeout": "10s parent Popen.communicate timeout + Job Object kill-on-close",
        "memory_cap": "512 MiB process commit limit via Win32 Job Object (JOB_OBJECT_LIMIT_PROCESS_MEMORY)",
        "cpu_cap": "Bounded by 10s wall-clock timeout",
        "env_scrubbing": "Only SYSTEMROOT, WINDIR, thread caps, and Python isolation flags (-I)",
    },
    "linux": {
        "wall_clock_timeout": "10s parent Popen.communicate timeout + process kill",
        "memory_cap": "RLIMIT_AS set post-import to max(1024 MiB, VmSize + 384 MiB)",
        "cpu_cap": "RLIMIT_CPU set to ceil(timeout_seconds)",
        "env_scrubbing": "Only thread caps and Python isolation flags (-I); zero parent env vars inherited",
    },
    "darwin": {
        "wall_clock_timeout": "10s parent Popen.communicate timeout + process kill",
        "memory_cap": "Not OS-enforced (macOS Mach VM does not reliably enforce RLIMIT_AS)",
        "cpu_cap": "RLIMIT_CPU set to ceil(timeout_seconds)",
        "env_scrubbing": "Only thread caps and Python isolation flags (-I); zero parent env vars inherited",
    },
}


class SandboxExecutionError(Exception):
    """Raised when sandboxed circuit construction fails safely."""


class SandboxTimeoutError(SandboxExecutionError):
    """Raised when sandboxed circuit construction exceeds its wall-clock timeout."""


@dataclass(frozen=True)
class SandboxSimulationResult:
    """In-child simulation outcome returned to the parent (counts already validated)."""

    qc: QuantumCircuit
    noise_model: NoiseModel | None
    counts: dict[str, int]
    circuit_depth: int
    transpiled_depth: int
    elapsed_ms: float
    measured: bool


def build_scrubbed_env() -> dict[str, str]:
    """Return a minimal environment containing zero inherited app secrets or user vars."""
    scrubbed: dict[str, str] = {
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "RAYON_NUM_THREADS": "1",
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    if sys.platform == "win32":
        for key in ("SYSTEMROOT", "WINDIR"):
            value = os.environ.get(key)
            if value:
                scrubbed[key] = value
    return scrubbed


def _attach_windows_memory_job(proc: subprocess.Popen[str], memory_limit_bytes: int) -> int | None:
    """Attach a Win32 Job Object capping child commit memory and killing on close."""
    if sys.platform != "win32":
        return None

    from ctypes import wintypes

    class _IoCounters(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_uint64),
            ("WriteOperationCount", ctypes.c_uint64),
            ("OtherOperationCount", ctypes.c_uint64),
            ("ReadTransferCount", ctypes.c_uint64),
            ("WriteTransferCount", ctypes.c_uint64),
            ("OtherTransferCount", ctypes.c_uint64),
        ]

    class _BasicLimitInfo(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _ExtendedLimitInfo(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _BasicLimitInfo),
            ("IoInfo", _IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    job_limit_process_memory = 0x00000100
    job_limit_kill_on_close = 0x00002000
    job_extended_limit_info_class = 9

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    job_handle = kernel32.CreateJobObjectW(None, None)
    if not job_handle:
        return None

    info = _ExtendedLimitInfo()
    info.BasicLimitInformation.LimitFlags = job_limit_process_memory | job_limit_kill_on_close
    info.ProcessMemoryLimit = memory_limit_bytes

    ok_set = kernel32.SetInformationJobObject(
        job_handle,
        job_extended_limit_info_class,
        ctypes.byref(info),
        ctypes.sizeof(info),
    )
    proc_handle = int(getattr(proc, "_handle", 0))
    if not ok_set or not proc_handle:
        kernel32.CloseHandle(job_handle)
        return None

    if not kernel32.AssignProcessToJobObject(job_handle, proc_handle):
        kernel32.CloseHandle(job_handle)
        return None

    return int(job_handle)


def _close_windows_job(job_handle: int | None) -> None:
    if job_handle is None or sys.platform != "win32":
        return
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle(job_handle)


def _validate_simulation_counts(counts: Any, *, shots: int, num_clbits: int) -> dict[str, int]:
    """Validate child-returned counts before the parent trusts them.

    Distinct-key bound: at most min(shots, 2**num_clbits) keys (each shot yields
    one outcome, and only 2**num_clbits bitstrings of the measured length exist).
    Keys may contain spaces (multi-register Aer output); the space-stripped key
    must be exactly num_clbits characters of 0/1.
    """
    prefix = "Sandbox worker returned invalid simulation counts"
    if not isinstance(counts, dict):
        raise SandboxExecutionError(f"{prefix}: expected an object.")
    max_distinct_keys = min(shots, 2**num_clbits)
    if len(counts) > max_distinct_keys:
        raise SandboxExecutionError(f"{prefix}: distinct key count {len(counts)} exceeds bound {max_distinct_keys}.")
    validated: dict[str, int] = {}
    total = 0
    for key, value in counts.items():
        if not isinstance(key, str):
            raise SandboxExecutionError(f"{prefix}: non-string key {key!r}.")
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise SandboxExecutionError(f"{prefix}: invalid count value for key {key!r}.")
        stripped = key.replace(" ", "")
        if len(stripped) != num_clbits or any(char not in "01" for char in stripped):
            raise SandboxExecutionError(f"{prefix}: invalid bitstring key {key!r}.")
        validated[key] = value
        total += value
    if total != shots:
        raise SandboxExecutionError(f"{prefix}: counts sum to {total}, expected {shots}.")
    return validated


def _run_worker_in_sandbox(
    payload: dict[str, Any],
    *,
    timeout_seconds: float,
    memory_limit_bytes: int,
    max_qubits: int,
    max_operations: int,
) -> tuple[QuantumCircuit, NoiseModel | None, dict[str, Any]]:
    """Spawn the worker with the given payload and validate its QPY/noise response."""
    payload_json = json.dumps(payload)

    # Per-spawn temporary home/cache dir for the scrubbed child (U3b follow-up):
    # the scrubbed env intentionally carries no HOME/USERPROFILE/APPDATA, so
    # user-cache resolution inside the child (e.g. Qiskit transpiler plugin
    # entry-point discovery during priming) previously fell back to a literal
    # relative "~/..." path under the child cwd, creating ./~ in the repo.
    # Pointing HOME/USERPROFILE/APPDATA/LOCALAPPDATA at a runner-generated temp
    # dir (never inherited parent values) keeps any such cache inside the temp
    # tree, which is removed when this context exits on every path (success,
    # timeout-kill, or error). The daemon cwd is unaffected.
    with tempfile.TemporaryDirectory(prefix="quantumui-sandbox-home-") as sandbox_home:
        child_env = build_scrubbed_env()
        child_env["HOME"] = sandbox_home
        if sys.platform == "win32":
            child_env["USERPROFILE"] = sandbox_home
            child_env["APPDATA"] = str(Path(sandbox_home) / "AppData" / "Roaming")
            child_env["LOCALAPPDATA"] = str(Path(sandbox_home) / "AppData" / "Local")

        proc = subprocess.Popen(  # noqa: S603  # Fixed sys.executable + internal worker path, shell=False
            [sys.executable, "-I", str(WORKER_PATH)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=child_env,
        )
        job_handle = _attach_windows_memory_job(proc, memory_limit_bytes=memory_limit_bytes)

        try:
            try:
                stdout, stderr = proc.communicate(input=payload_json, timeout=timeout_seconds)
            except subprocess.TimeoutExpired as exc:
                proc.kill()
                proc.communicate()
                raise SandboxTimeoutError(
                    f"Circuit construction timed out after {timeout_seconds:.1f}s and was terminated safely."
                ) from exc
        finally:
            _close_windows_job(job_handle)

    if len(stdout.encode("utf-8")) > MAX_WORKER_STDOUT_BYTES:
        raise SandboxExecutionError("Circuit output exceeded the local sandbox size limit.")

    if not stdout.strip():
        if "MemoryError" in stderr or proc.returncode in (-9, 137):
            raise SandboxExecutionError("Circuit construction exceeded the local sandbox memory limit.")
        raise SandboxExecutionError(
            "Circuit construction stopped unexpectedly in the local sandbox before returning a circuit."
        )

    try:
        response: dict[str, Any] = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise SandboxExecutionError("Sandbox worker returned an invalid response payload.") from exc

    if not response.get("ok"):
        error_msg = str(response.get("error") or "Circuit construction failed in the local sandbox.")
        raise SandboxExecutionError(error_msg)

    qpy_b64 = response.get("qpy_b64")
    if not isinstance(qpy_b64, str) or not qpy_b64:
        raise SandboxExecutionError("Sandbox worker did not return a serialized circuit.")

    try:
        qpy_bytes = base64.b64decode(qpy_b64, validate=True)
    except Exception as exc:
        raise SandboxExecutionError(f"Could not deserialize validated QPY circuit: {exc}") from exc

    if len(qpy_bytes) > MAX_WORKER_STDOUT_BYTES:
        raise SandboxExecutionError("Serialized circuit exceeded the local sandbox size limit.")

    try:
        circuits = qpy.load(io.BytesIO(qpy_bytes))
    except Exception as exc:
        raise SandboxExecutionError(f"Could not deserialize validated QPY circuit: {exc}") from exc

    if not circuits or len(circuits) != 1 or not isinstance(circuits[0], QuantumCircuit):
        raise SandboxExecutionError("Sandbox worker returned an empty or invalid QPY circuit.")

    qc = circuits[0]
    if qc.num_qubits < 1 or qc.num_qubits > max_qubits:
        raise SandboxExecutionError(
            f"Local simulator circuits must use between 1 and {max_qubits} qubits (this circuit uses {qc.num_qubits})."
        )
    if qc.size() > max_operations:
        raise SandboxExecutionError(
            f"Local simulator circuits may contain at most {max_operations} operations (this circuit has {qc.size()})."
        )

    noise_model: NoiseModel | None = None
    raw_noise = response.get("noise_model")
    if raw_noise is not None:
        try:
            noise_model = deserialize_noise_model(raw_noise)
        except Exception as exc:
            raise SandboxExecutionError(f"Could not deserialize validated NoiseModel: {exc}") from exc

    return qc, noise_model, response


def run_circuit_in_sandbox(
    code_str: str,
    *,
    timeout_seconds: float = DEFAULT_BUILD_TIMEOUT_SECONDS,
    memory_limit_bytes: int = WINDOWS_MEMORY_LIMIT_BYTES,
    max_qubits: int = MAX_SIMULATOR_QUBITS,
    max_operations: int = MAX_CIRCUIT_OPERATIONS,
) -> tuple[QuantumCircuit, NoiseModel | None]:
    """Build pre-validated circuit code in a scrubbed-env child process (build-only)."""
    payload: dict[str, Any] = {
        "code": code_str,
        "max_qubits": max_qubits,
        "max_operations": max_operations,
        "timeout_seconds": timeout_seconds,
        "linux_memory_headroom_bytes": LINUX_MEMORY_HEADROOM_BYTES,
    }
    qc, noise_model, _response = _run_worker_in_sandbox(
        payload,
        timeout_seconds=timeout_seconds,
        memory_limit_bytes=memory_limit_bytes,
        max_qubits=max_qubits,
        max_operations=max_operations,
    )
    return qc, noise_model


def run_simulation_in_sandbox(
    code_str: str,
    *,
    shots: int,
    seed_simulator: int | None,
    optimization_level: int,
    timeout_seconds: float = DEFAULT_BUILD_TIMEOUT_SECONDS,
    memory_limit_bytes: int = WINDOWS_MEMORY_LIMIT_BYTES,
    max_qubits: int = MAX_SIMULATOR_QUBITS,
    max_operations: int = MAX_CIRCUIT_OPERATIONS,
) -> SandboxSimulationResult:
    """Build a circuit and simulate it (transpile-depth + Aer run) in the child."""
    payload: dict[str, Any] = {
        "code": code_str,
        "max_qubits": max_qubits,
        "max_operations": max_operations,
        "timeout_seconds": timeout_seconds,
        "linux_memory_headroom_bytes": LINUX_MEMORY_HEADROOM_BYTES,
        "simulate": True,
        "shots": shots,
        "seed_simulator": seed_simulator,
        "optimization_level": optimization_level,
    }
    qc, noise_model, response = _run_worker_in_sandbox(
        payload,
        timeout_seconds=timeout_seconds,
        memory_limit_bytes=memory_limit_bytes,
        max_qubits=max_qubits,
        max_operations=max_operations,
    )

    prefix = "Sandbox worker returned an invalid simulation result"
    circuit_depth = response.get("circuit_depth")
    if isinstance(circuit_depth, bool) or not isinstance(circuit_depth, int) or circuit_depth < 0:
        raise SandboxExecutionError(f"{prefix}: invalid circuit_depth.")
    transpiled_depth = response.get("transpiled_depth")
    if isinstance(transpiled_depth, bool) or not isinstance(transpiled_depth, int) or transpiled_depth < 0:
        raise SandboxExecutionError(f"{prefix}: invalid transpiled_depth.")
    elapsed_ms = response.get("elapsed_ms")
    if isinstance(elapsed_ms, bool) or not isinstance(elapsed_ms, int | float) or not math.isfinite(elapsed_ms):
        raise SandboxExecutionError(f"{prefix}: invalid elapsed_ms.")
    if elapsed_ms < 0:
        raise SandboxExecutionError(f"{prefix}: invalid elapsed_ms.")
    measured = response.get("measured")
    if not isinstance(measured, bool):
        raise SandboxExecutionError(f"{prefix}: invalid measured flag.")

    if measured:
        counts = _validate_simulation_counts(response.get("counts"), shots=shots, num_clbits=qc.num_clbits)
    else:
        if not isinstance(response.get("counts"), dict):
            raise SandboxExecutionError("Sandbox worker returned invalid simulation counts: expected an object.")
        counts = {}

    return SandboxSimulationResult(
        qc=qc,
        noise_model=noise_model,
        counts=counts,
        circuit_depth=circuit_depth,
        transpiled_depth=transpiled_depth,
        elapsed_ms=float(elapsed_ms),
        measured=measured,
    )
