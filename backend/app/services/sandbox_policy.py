"""Shared closed-symbol allowlist and runtime proxy helpers for local circuit sandboxing.

Defense-in-depth note:
This policy is shared by static AST validation (`validation.py`) and the isolated
child worker (`sandbox_worker.py`) so static checks and runtime symbol exposure
never drift. It is a local-mode defense-in-depth layer, not a complete OS/VM sandbox.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any

MAX_SIMULATOR_QUBITS = 20
MAX_CIRCUIT_OPERATIONS = 5000
# Single child wall-clock budget shared by build-only and simulate modes. Raised
# 5s -> 10s in U3b Unit 3 per the Q2 coordinator decision: simulate mode now also
# transpiles and runs Aer in the child, and cold import+transpile+run measured
# ~2.08s median (external ~2.29s) on the dev machine before priming.
DEFAULT_BUILD_TIMEOUT_SECONDS = 10.0
WINDOWS_MEMORY_LIMIT_BYTES = 512 * 1024 * 1024
LINUX_MEMORY_HEADROOM_BYTES = 384 * 1024 * 1024
LINUX_MEMORY_MIN_BYTES = 1024 * 1024 * 1024
MAX_WORKER_STDOUT_BYTES = 10 * 1024 * 1024

ALLOWED_BARE_IMPORTS: frozenset[str] = frozenset({"math"})

ALLOWED_FROM_IMPORTS: dict[str, frozenset[str]] = {
    "qiskit": frozenset({"QuantumCircuit", "QuantumRegister", "ClassicalRegister"}),
    "qiskit.circuit": frozenset(
        {"QuantumCircuit", "QuantumRegister", "ClassicalRegister", "Parameter", "ParameterVector"}
    ),
    "qiskit.circuit.library": frozenset(
        {
            "HGate",
            "XGate",
            "YGate",
            "ZGate",
            "SGate",
            "SdgGate",
            "TGate",
            "TdgGate",
            "RXGate",
            "RYGate",
            "RZGate",
            "PhaseGate",
            "CXGate",
            "CZGate",
            "SwapGate",
            "CCXGate",
        }
    ),
    "qiskit_aer.noise": frozenset(
        {
            "NoiseModel",
            "ReadoutError",
            "depolarizing_error",
            "amplitude_damping_error",
            "phase_damping_error",
            "phase_amplitude_damping_error",
            "thermal_relaxation_error",
            "pauli_error",
            "reset_error",
        }
    ),
    "qiskit_aer": frozenset({"noise"}),
    "math": frozenset(
        {
            "pi",
            "tau",
            "e",
            "sqrt",
            "sin",
            "cos",
            "tan",
            "asin",
            "acos",
            "atan",
            "atan2",
            "exp",
            "log",
            "log2",
            "log10",
            "fabs",
            "floor",
            "ceil",
            "isclose",
        }
    ),
}

FORBIDDEN_NAMES: frozenset[str] = frozenset(
    {
        "eval",
        "exec",
        "open",
        "compile",
        "getattr",
        "setattr",
        "delattr",
        "globals",
        "locals",
        "vars",
        "dir",
        "type",
        "object",
        "breakpoint",
        "input",
        "memoryview",
        "__import__",
        "__builtins__",
        "__loader__",
        "__spec__",
        "__file__",
        "__name__",
        "__package__",
        "__build_class__",
    }
)

FORBIDDEN_ATTRIBUTES: frozenset[str] = frozenset(
    {
        # Qiskit file-I/O, QASM, and serialization helpers
        "from_qasm_file",
        "from_qasm_str",
        "qasm",
        "load",
        "loads",
        "dump",
        "dumps",
        "to_file",
        "from_file",
        "save",
        "savefig",
        "write",
        "read",
        "qasm2",
        "qasm3",
        "qpy",
        # Format-string attribute traversal helpers
        "format",
        "format_map",
        # Module, frame, and OS escape attributes
        "os",
        "sys",
        "io",
        "builtins",
        "importlib",
        "subprocess",
        "socket",
        "pathlib",
        "shutil",
        "ctypes",
        "pickle",
        "tempfile",
        "urllib",
        "http",
        "requests",
        "threading",
        "multiprocessing",
        "signal",
        "inspect",
        "traceback",
        "frame",
        "f_globals",
        "f_builtins",
        "f_locals",
        "gi_frame",
        "cr_frame",
        "ag_frame",
        "tb_frame",
        "environ",
        "system",
        "popen",
    }
)


class FrozenModuleProxy:
    """Read-only proxy exposing only explicitly allowlisted symbols (never a raw module)."""

    __slots__ = ("_proxy_exports", "_proxy_name")

    def __init__(self, name: str, exports: Mapping[str, Any]) -> None:
        object.__setattr__(self, "_proxy_name", name)
        object.__setattr__(self, "_proxy_exports", dict(exports))

    def __getattr__(self, attr: str) -> Any:
        exports: dict[str, Any] = object.__getattribute__(self, "_proxy_exports")
        if attr in exports:
            return exports[attr]
        name: str = object.__getattribute__(self, "_proxy_name")
        raise AttributeError(f"Access to '{name}.{attr}' is not allowed in the QuantumUI sandbox.")

    def __setattr__(self, attr: str, value: Any) -> None:
        raise TypeError("Sandbox module proxies are read-only.")

    def __delattr__(self, attr: str) -> None:
        raise TypeError("Sandbox module proxies are read-only.")

    def __dir__(self) -> list[str]:
        exports: dict[str, Any] = object.__getattribute__(self, "_proxy_exports")
        return sorted(exports.keys())

    def __repr__(self) -> str:
        name: str = object.__getattribute__(self, "_proxy_name")
        return f"<FrozenModuleProxy '{name}'>"


def make_guarded_quantum_register(real_cls: Any, max_qubits: int = MAX_SIMULATOR_QUBITS) -> Callable[..., Any]:
    """Wrap QuantumRegister construction to enforce max_qubits before allocation."""

    def guarded_quantum_register(*args: Any, **kwargs: Any) -> Any:
        size = args[0] if args else kwargs.get("size")
        if isinstance(size, int) and not isinstance(size, bool):
            if size < 1 or size > max_qubits:
                raise ValueError(
                    f"Local simulator registers must use between 1 and {max_qubits} qubits (requested {size})."
                )
        return real_cls(*args, **kwargs)

    return guarded_quantum_register


def make_guarded_quantum_circuit(
    real_cls: Any,
    quantum_register_cls: Any,
    max_qubits: int = MAX_SIMULATOR_QUBITS,
) -> Callable[..., Any]:
    """Wrap QuantumCircuit construction to enforce max_qubits before allocation."""

    def guarded_quantum_circuit(*args: Any, **kwargs: Any) -> Any:
        if args:
            first = args[0]
            if isinstance(first, int) and not isinstance(first, bool):
                if first < 0 or first > max_qubits:
                    raise ValueError(
                        f"Local simulator circuits must use between 1 and {max_qubits} qubits (requested {first})."
                    )
            else:
                total_qubits = 0
                for arg in args:
                    if isinstance(arg, quantum_register_cls):
                        total_qubits += int(arg.size)
                    elif isinstance(arg, int) and not isinstance(arg, bool):
                        total_qubits += arg
                if total_qubits > max_qubits:
                    raise ValueError(
                        f"Local simulator circuits must use between 1 and {max_qubits} qubits "
                        f"(requested {total_qubits})."
                    )
        return real_cls(*args, **kwargs)

    return guarded_quantum_circuit


def load_allowed_symbol_exports(
    *,
    include_noise: bool = True,
    max_qubits: int = MAX_SIMULATOR_QUBITS,
) -> dict[str, dict[str, Any]]:
    """Build the closed symbol export tables used by proxy-only sandbox imports."""
    from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister
    from qiskit.circuit import Parameter, ParameterVector
    from qiskit.circuit.library import (
        CCXGate,
        CXGate,
        CZGate,
        HGate,
        PhaseGate,
        RXGate,
        RYGate,
        RZGate,
        SdgGate,
        SGate,
        SwapGate,
        TdgGate,
        TGate,
        XGate,
        YGate,
        ZGate,
    )

    guarded_qr = make_guarded_quantum_register(QuantumRegister, max_qubits=max_qubits)
    guarded_qc = make_guarded_quantum_circuit(QuantumCircuit, QuantumRegister, max_qubits=max_qubits)

    math_exports = {name: getattr(math, name) for name in ALLOWED_FROM_IMPORTS["math"]}
    qiskit_core = {
        "QuantumCircuit": guarded_qc,
        "QuantumRegister": guarded_qr,
        "ClassicalRegister": ClassicalRegister,
    }
    qiskit_circuit = {
        **qiskit_core,
        "Parameter": Parameter,
        "ParameterVector": ParameterVector,
    }
    qiskit_library = {
        "HGate": HGate,
        "XGate": XGate,
        "YGate": YGate,
        "ZGate": ZGate,
        "SGate": SGate,
        "SdgGate": SdgGate,
        "TGate": TGate,
        "TdgGate": TdgGate,
        "RXGate": RXGate,
        "RYGate": RYGate,
        "RZGate": RZGate,
        "PhaseGate": PhaseGate,
        "CXGate": CXGate,
        "CZGate": CZGate,
        "SwapGate": SwapGate,
        "CCXGate": CCXGate,
    }

    exports: dict[str, dict[str, Any]] = {
        "math": math_exports,
        "qiskit": qiskit_core,
        "qiskit.circuit": qiskit_circuit,
        "qiskit.circuit.library": qiskit_library,
    }

    if include_noise:
        from qiskit_aer.noise import (
            NoiseModel,
            ReadoutError,
            amplitude_damping_error,
            depolarizing_error,
            pauli_error,
            phase_amplitude_damping_error,
            phase_damping_error,
            reset_error,
            thermal_relaxation_error,
        )

        noise_exports: dict[str, Any] = {
            "NoiseModel": NoiseModel,
            "ReadoutError": ReadoutError,
            "depolarizing_error": depolarizing_error,
            "amplitude_damping_error": amplitude_damping_error,
            "phase_damping_error": phase_damping_error,
            "phase_amplitude_damping_error": phase_amplitude_damping_error,
            "thermal_relaxation_error": thermal_relaxation_error,
            "pauli_error": pauli_error,
            "reset_error": reset_error,
        }
        exports["qiskit_aer.noise"] = noise_exports
        exports["qiskit_aer"] = {"noise": FrozenModuleProxy("qiskit_aer.noise", noise_exports)}

    return exports


def build_restricted_import(
    symbol_exports: Mapping[str, Mapping[str, Any]],
) -> Callable[..., FrozenModuleProxy]:
    """Return an __import__ replacement that only serves FrozenModuleProxy objects."""

    def _restricted_import(
        name: str,
        globals: Mapping[str, Any] | None = None,
        locals: Mapping[str, Any] | None = None,
        fromlist: Sequence[str] = (),
        level: int = 0,
    ) -> FrozenModuleProxy:
        if level != 0:
            raise ImportError("Relative imports are not allowed in experiment code.")

        if not fromlist:
            if name in ALLOWED_BARE_IMPORTS and name in symbol_exports:
                return FrozenModuleProxy(name, symbol_exports[name])
            raise ImportError(
                f"Import of '{name}' is not allowed. Use explicit allowlisted imports "
                "(for example, 'from qiskit import QuantumCircuit' or 'import math')."
            )

        allowed_symbols = ALLOWED_FROM_IMPORTS.get(name)
        module_exports = symbol_exports.get(name)
        if allowed_symbols is None or module_exports is None:
            raise ImportError(f"Import from '{name}' is not allowed in the QuantumUI sandbox.")

        selected: dict[str, Any] = {}
        for symbol in fromlist:
            if symbol == "*" or symbol not in allowed_symbols or symbol not in module_exports:
                raise ImportError(f"Import of '{symbol}' from '{name}' is not allowed in the QuantumUI sandbox.")
            selected[symbol] = module_exports[symbol]
        return FrozenModuleProxy(name, selected)

    return _restricted_import


def build_safe_builtins(symbol_exports: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Construct the minimal __builtins__ mapping exposed to sandboxed exec()."""
    return {
        "None": None,
        "True": True,
        "False": False,
        "abs": abs,
        "min": min,
        "max": max,
        "round": round,
        "len": len,
        "range": range,
        "enumerate": enumerate,
        "zip": zip,
        "list": list,
        "tuple": tuple,
        "dict": dict,
        "int": int,
        "float": float,
        "str": str,
        "bool": bool,
        "sum": sum,
        "pow": pow,
        "__import__": build_restricted_import(symbol_exports),
    }
