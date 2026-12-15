import ast
import base64
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from app.models.schemas import ExecutionConfig, ExecutionStatus, NoiseMetadata
from app.services.execution import (
    CircuitBuildError,
    ExecutionService,
    build_circuit_and_noise_model,
    describe_circuit_code,
)
from app.services.noise_serialization import deserialize_noise_model, serialize_noise_model
from app.services.sandbox_policy import (
    DEFAULT_BUILD_TIMEOUT_SECONDS,
    LINUX_MEMORY_HEADROOM_BYTES,
    LINUX_MEMORY_MIN_BYTES,
    MAX_WORKER_STDOUT_BYTES,
    WINDOWS_MEMORY_LIMIT_BYTES,
    FrozenModuleProxy,
    build_restricted_import,
    build_safe_builtins,
    load_allowed_symbol_exports,
)
from app.services.sandbox_runner import (
    PLATFORM_LIMITS,
    WORKER_PATH,
    SandboxExecutionError,
    _validate_simulation_counts,
    build_scrubbed_env,
    run_circuit_in_sandbox,
    run_simulation_in_sandbox,
)
from app.services.templates import TEMPLATES_CATALOG
from app.services.validation import validate_code
from qiskit import QuantumCircuit, QuantumRegister, qpy
from qiskit_aer.noise import NoiseModel, ReadoutError, amplitude_damping_error, depolarizing_error, phase_damping_error


@pytest.mark.parametrize(
    ("case_name", "code"),
    [
        (
            "qiskit_qasm2_os_import",
            "import qiskit.qasm2\nfrom qiskit import QuantumCircuit\n"
            "x = qiskit.qasm2.os.environ\nqc = QuantumCircuit(1, 1)\n",
        ),
        (
            "from_qiskit_import_qasm2",
            "from qiskit import QuantumCircuit, qasm2\nqc = QuantumCircuit(1, 1)\n",
        ),
        (
            "from_qasm_file_class",
            "from qiskit import QuantumCircuit\nqc = QuantumCircuit.from_qasm_file('/etc/passwd')\n",
        ),
        (
            "from_qasm_file_instance",
            "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nqc.from_qasm_file('README.md')\n",
        ),
        (
            "qasm2_load",
            "from qiskit.qasm2 import load\nfrom qiskit import QuantumCircuit\nqc = load('README.md')\n",
        ),
        (
            "qasm2_dump",
            "from qiskit.qasm2 import dump\nfrom qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\ndump(qc, 'out.qasm')\n",
        ),
        (
            "draw_with_filename_kwarg",
            "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nqc.h(0)\nqc.draw(filename='pwn.txt')\n",
        ),
        (
            "draw_with_positional_filename",
            "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nqc.h(0)\nqc.draw('text', None, 'pwn.txt')\n",
        ),
        (
            "draw_with_unpacked_kwargs",
            "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nopts = {'filename': 'pwn.txt'}\nqc.draw(**opts)\n",
        ),
        (
            "save_load_helpers",
            "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nqc.save('out.bin')\n",
        ),
        (
            "dunder_class_subclasses_chain",
            "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\n"
            "subs = ().__class__.__base__.__subclasses__()\n",
        ),
        (
            "fstring_dunder_traversal",
            "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\ns = f'{qc.__class__}'\n",
        ),
        (
            "format_string_traversal",
            "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\ns = '{0.__class__.__mro__}'.format(qc)\n",
        ),
        (
            "getattr_direct",
            "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\ngetattr(qc, 'h')(0)\n",
        ),
        (
            "getattr_aliased",
            "from qiskit import QuantumCircuit\ng = getattr\nqc = QuantumCircuit(1, 1)\ng(qc, 'h')(0)\n",
        ),
        (
            "string_built_dunder_import",
            "from qiskit import QuantumCircuit\nm = __import__('o' + 's')\nqc = QuantumCircuit(1, 1)\n",
        ),
        (
            "importlib_dynamic_import",
            "import importlib\nfrom qiskit import QuantumCircuit\nm = importlib.import_module('os')\nqc = QuantumCircuit(1, 1)\n",
        ),
        (
            "os_environ_access",
            "import os\nfrom qiskit import QuantumCircuit\nval = os.environ.get('PATH')\nqc = QuantumCircuit(1, 1)\n",
        ),
        (
            "socket_network_access",
            "import socket\nfrom qiskit import QuantumCircuit\nsocket.create_connection(('127.0.0.1', 80))\nqc = QuantumCircuit(1, 1)\n",
        ),
        (
            "urllib_network_access",
            "import urllib.request\nfrom qiskit import QuantumCircuit\nurllib.request.urlopen('https://example.com')\nqc = QuantumCircuit(1, 1)\n",
        ),
        (
            "http_client_network_access",
            "import http.client\nfrom qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\n",
        ),
        (
            "bare_import_qiskit",
            "import qiskit\nqc = qiskit.QuantumCircuit(1, 1)\n",
        ),
        (
            "wildcard_import_qiskit",
            "from qiskit import *\nqc = QuantumCircuit(1, 1)\n",
        ),
        (
            "while_infinite_loop",
            "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nwhile True:\n    pass\n",
        ),
        (
            "static_qubit_cap_exceeded",
            "from qiskit import QuantumCircuit\nqc = QuantumCircuit(100, 100)\nqc.h(0)\nqc.measure(0, 0)\n",
        ),
    ],
)
def test_adversarial_code_rejected_statically_and_at_execution(case_name: str, code: str) -> None:
    report = validate_code(code)
    assert not report.is_valid, f"Case '{case_name}' unexpectedly passed static validation"
    assert report.errors

    result = ExecutionService.execute(code, ExecutionConfig(shots=64))
    assert result.status == ExecutionStatus.FAILED
    assert result.raw_result is None


def test_build_circuit_self_validates_without_spawning_subprocess() -> None:
    unsafe_code = "import os\nfrom qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\n"
    with patch("app.services.execution.run_circuit_in_sandbox") as mock_runner:
        with pytest.raises(CircuitBuildError, match="did not pass checks"):
            build_circuit_and_noise_model(unsafe_code)
        mock_runner.assert_not_called()


def test_runtime_restricted_import_returns_only_frozen_proxies() -> None:
    exports = load_allowed_symbol_exports(include_noise=True)
    restricted = build_restricted_import(exports)

    math_proxy = restricted("math")
    assert isinstance(math_proxy, FrozenModuleProxy)
    assert math_proxy.pi == pytest.approx(3.1415926535, rel=1e-6)
    with pytest.raises(AttributeError):
        _ = math_proxy.os
    with pytest.raises(TypeError):
        math_proxy.pi = 0

    aer_proxy = restricted("qiskit_aer", fromlist=("noise",))
    assert isinstance(aer_proxy, FrozenModuleProxy)
    assert isinstance(aer_proxy.noise, FrozenModuleProxy)
    with pytest.raises(AttributeError):
        _ = aer_proxy.noise.os
    with pytest.raises(TypeError):
        aer_proxy.noise.NoiseModel = None

    with pytest.raises(ImportError):
        restricted("os")
    with pytest.raises(ImportError):
        restricted("qiskit.qasm2", fromlist=("load",))
    with pytest.raises(ImportError):
        restricted("qiskit", fromlist=("*",))


def test_proxy_mutation_blocked_in_sandbox_execution() -> None:
    code = (
        "from qiskit import QuantumCircuit\n"
        "import math\n"
        "math.pi = 0\n"
        "qc = QuantumCircuit(1, 1)\n"
        "qc.h(0)\n"
        "qc.measure(0, 0)\n"
    )
    result = ExecutionService.execute(code, ExecutionConfig(shots=64))
    assert result.status == ExecutionStatus.FAILED
    assert result.raw_result is None
    assert "read-only" in (result.error_message or "").lower()


def test_dynamic_qubit_cap_and_tensor_growth_fail_safely() -> None:
    dynamic_over_limit = (
        "from qiskit import QuantumCircuit\nn = 25\nqc = QuantumCircuit(n, n)\nqc.h(0)\nqc.measure(0, 0)\n"
    )
    res_dynamic = ExecutionService.execute(dynamic_over_limit, ExecutionConfig(shots=64))
    assert res_dynamic.status == ExecutionStatus.FAILED
    assert "between 1 and 20 qubits" in (res_dynamic.error_message or "")

    tensor_growth = (
        "from qiskit import QuantumCircuit\n"
        "qc = QuantumCircuit(2, 2)\n"
        "qc.h(0)\n"
        "for _ in range(4):\n"
        "    qc = qc.tensor(qc)\n"
    )
    res_tensor = ExecutionService.execute(tensor_growth, ExecutionConfig(shots=64))
    assert res_tensor.status == ExecutionStatus.FAILED
    assert res_tensor.raw_result is None


def test_operation_count_cap_enforced() -> None:
    code = (
        "from qiskit import QuantumCircuit\n"
        "qc = QuantumCircuit(1, 1)\n"
        "for _ in range(5100):\n"
        "    qc.h(0)\n"
        "qc.measure(0, 0)\n"
    )
    result = ExecutionService.execute(code, ExecutionConfig(shots=64))
    assert result.status == ExecutionStatus.FAILED
    assert "at most 5000 operations" in (result.error_message or "")


def test_runtime_runaway_loop_killed_by_default_timeout() -> None:
    runaway_code = (
        "from qiskit import QuantumCircuit\n"
        "qc = QuantumCircuit(1, 1)\n"
        "for _ in range(10**9):\n"
        "    pass\n"
        "qc.h(0)\n"
        "qc.measure(0, 0)\n"
    )
    # Raised 5s -> 10s in U3b Unit 3 (Q2 decision): build+simulate share one child budget.
    assert DEFAULT_BUILD_TIMEOUT_SECONDS == 10.0
    result = ExecutionService.execute(runaway_code, ExecutionConfig(shots=64))
    assert result.status == ExecutionStatus.FAILED
    assert result.raw_result is None
    assert "timed out" in (result.error_message or "").lower()


def test_memory_blowup_fails_safely() -> None:
    blowup_code = (
        "from qiskit import QuantumCircuit\n"
        "qc = QuantumCircuit(1, 1)\n"
        "blob = 'a' * (700 * 1024 * 1024)\n"
        "qc.h(0)\n"
        "qc.measure(0, 0)\n"
    )
    result = ExecutionService.execute(blowup_code, ExecutionConfig(shots=64))
    assert result.status == ExecutionStatus.FAILED
    assert result.raw_result is None


def test_canary_env_var_never_leaks_into_child_or_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    canary_key = "QUANTUMUI_CANARY_SECRET"
    canary_val = "canary-never-leak-u3-98765"
    monkeypatch.setenv(canary_key, canary_val)
    assert os.environ.get(canary_key) == canary_val

    # 1. Scrubbed env dict must exclude parent secrets/canaries.
    scrubbed = build_scrubbed_env()
    assert canary_key not in scrubbed
    assert canary_val not in scrubbed.values()

    # 2. Isolated child OS process spawned with scrubbed env literally cannot see the canary.
    probe = subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-I",
            "-c",
            "import os; print('FOUND' if 'QUANTUMUI_CANARY_SECRET' in os.environ else 'ABSENT')",
        ],
        env=scrubbed,
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    assert probe.stdout.strip() == "ABSENT"

    # 3. Adversarial experiment code attempting to read the canary fails safely without echoing it.
    attempt = (
        "import os\n"
        "from qiskit import QuantumCircuit\n"
        "secret = os.environ.get('QUANTUMUI_CANARY_SECRET')\n"
        "qc = QuantumCircuit(1, 1)\n"
    )
    result = ExecutionService.execute(attempt, ExecutionConfig(shots=64))
    assert result.status == ExecutionStatus.FAILED
    assert canary_val not in (result.error_message or "")


def test_audit_tripwire_blocks_open_socket_subprocess_and_ctypes() -> None:
    probe_script = (
        "import sys, socket, subprocess, ctypes\n"
        f"sys.path.insert(0, {str(WORKER_PATH.parents[2])!r})\n"
        "from app.services.sandbox_worker import _install_audit_tripwire\n"
        "_install_audit_tripwire()\n"
        "lib_name = 'kernel32' if sys.platform == 'win32' else None\n"
        "blocked = []\n"
        "for label, fn in [\n"
        "    ('open', lambda: open('README.md', 'r')),\n"
        "    ('socket', lambda: socket.socket()),\n"
        "    ('subprocess', lambda: subprocess.Popen([sys.executable, '-V'])),\n"
        "    ('ctypes', lambda: ctypes.CDLL(lib_name)),\n"
        "]:\n"
        "    try:\n"
        "        fn()\n"
        "    except PermissionError:\n"
        "        blocked.append(label)\n"
        "print(','.join(blocked))\n"
    )
    proc = subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-c", probe_script],
        env=build_scrubbed_env(),
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    assert proc.stdout.strip().split(",") == ["open", "socket", "subprocess", "ctypes"]


def test_sandbox_policy_guarded_constructors_and_proxy_methods() -> None:
    exports = load_allowed_symbol_exports(include_noise=True, max_qubits=20)
    builtins_map = build_safe_builtins(exports)
    assert "__import__" in builtins_map

    math_proxy = builtins_map["__import__"]("math")
    assert "pi" in dir(math_proxy)
    assert "FrozenModuleProxy" in repr(math_proxy)
    with pytest.raises(TypeError):
        delattr(math_proxy, "pi")
    with pytest.raises(ImportError):
        builtins_map["__import__"]("math", level=1)

    guarded_qr = exports["qiskit"]["QuantumRegister"]
    guarded_qc = exports["qiskit"]["QuantumCircuit"]
    qr = guarded_qr(2)
    assert isinstance(qr, QuantumRegister)
    qc = guarded_qc(qr)
    assert isinstance(qc, QuantumCircuit)
    assert qc.num_qubits == 2

    with pytest.raises(ValueError, match="between 1 and 20 qubits"):
        guarded_qr(25)
    with pytest.raises(ValueError, match="between 1 and 20 qubits"):
        guarded_qc(25, 25)
    with pytest.raises(ValueError, match="between 1 and 20 qubits"):
        guarded_qc(QuantumRegister(12), QuantumRegister(12))


def test_noise_model_pure_json_roundtrip_and_malformed_payload_rejection() -> None:
    nm = NoiseModel()
    nm.add_all_qubit_quantum_error(depolarizing_error(0.05, 1), ["h"])
    nm.add_quantum_error(amplitude_damping_error(0.1).compose(phase_damping_error(0.05)), ["id"], [0])
    nm.add_all_qubit_readout_error(ReadoutError([[0.95, 0.05], [0.1, 0.9]]))
    nm.add_readout_error(ReadoutError([[0.9, 0.1], [0.2, 0.8]]), [1])

    serialized = serialize_noise_model(nm)
    restored = deserialize_noise_model(serialized)
    assert restored == nm

    for bad_payload in [
        "not-a-dict",
        {"default_quantum_errors": "bad"},
        {"default_quantum_errors": {"h": []}},
        {"default_quantum_errors": {"h": [[]]}},
        {"default_quantum_errors": {"h": [[[]]]}},
        {"default_quantum_errors": {"h": [[["bad"]]]}},
        {"local_quantum_errors": {"h": "bad"}},
        {"local_quantum_errors": {"h": ["bad"]}},
        {"local_quantum_errors": {"h": [{"qubits": ["x"], "kraus": []}]}},
        {"default_readout_error": []},
        {"default_readout_error": [[]]},
        {"default_readout_error": [[True]]},
        {"local_readout_errors": "bad"},
        {"local_readout_errors": ["bad"]},
        {"local_readout_errors": [{"qubits": ["x"], "probabilities": [[1.0]]}]},
    ]:
        with pytest.raises(ValueError):
            deserialize_noise_model(bad_payload)


def test_sandbox_runner_defends_against_malformed_worker_output() -> None:
    def _run_with_mocked_output(stdout: str, stderr: str = "", returncode: int = 0) -> None:
        fake_proc = MagicMock()
        fake_proc.communicate.return_value = (stdout, stderr)
        fake_proc.returncode = returncode
        fake_proc._handle = 0
        with patch("app.services.sandbox_runner.subprocess.Popen", return_value=fake_proc):
            run_circuit_in_sandbox("from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\n")

    with pytest.raises(SandboxExecutionError, match="size limit"):
        _run_with_mocked_output("x" * (MAX_WORKER_STDOUT_BYTES + 1))
    with pytest.raises(SandboxExecutionError, match="memory limit"):
        _run_with_mocked_output("", stderr="MemoryError", returncode=1)
    with pytest.raises(SandboxExecutionError, match="stopped unexpectedly"):
        _run_with_mocked_output("", stderr="", returncode=1)
    with pytest.raises(SandboxExecutionError, match="invalid response payload"):
        _run_with_mocked_output("not-json")
    with pytest.raises(SandboxExecutionError, match="did not return a serialized circuit"):
        _run_with_mocked_output('{"ok": true}')
    with pytest.raises(SandboxExecutionError, match="deserialize validated QPY"):
        _run_with_mocked_output('{"ok": true, "qpy_b64": "!!!not-base64!!!"}')


def test_seeded_ideal_coin_flipper_pinned_baseline_exact() -> None:
    # Pinned BEFORE any production change for the U3b sandbox simulation move.
    # Later units must reproduce these values EXACTLY (not approximately).
    # Shots/seed mirror tests/test_execution.py seeded noisy Bell (1000 / 42).
    code = TEMPLATES_CATALOG["coin-flipper"].qiskit_code
    config = ExecutionConfig(shots=1000, seed_simulator=42)

    start = time.perf_counter()
    first = ExecutionService.execute(code, config)
    elapsed_s = time.perf_counter() - start
    # Generous, slow-CI-tolerant bound only; this is not a performance gate.
    assert elapsed_s < 30.0, f"seeded ideal execution elapsed={elapsed_s:.3f}s exceeded generous 30s bound"
    second = ExecutionService.execute(code, config)

    expected_noise_metadata = NoiseMetadata(
        enabled=False,
        noise_instructions=[],
        noise_qubits=[],
        basis_gates=[],
        summary="Ideal noiseless local Aer simulation.",
    )
    expected_noise_model = {
        "enabled": False,
        "noise_instructions": [],
        "noise_qubits": [],
        "basis_gates": [],
        "summary": "Ideal noiseless local Aer simulation.",
    }

    assert first.status == ExecutionStatus.COMPLETE
    assert second.status == ExecutionStatus.COMPLETE
    assert first.raw_result == {"0": 514, "1": 486}
    assert first.noise_metadata == expected_noise_metadata
    assert first.noise_metadata.dump_dict() == expected_noise_model
    assert first.backend_metadata["noise_model"] == expected_noise_model
    assert first.backend_metadata["circuit_depth"] == 2
    assert first.backend_metadata["transpiled_depth"] == 2

    assert second.raw_result == first.raw_result
    assert second.noise_metadata == first.noise_metadata
    assert second.backend_metadata["noise_model"] == first.backend_metadata["noise_model"]
    assert second.backend_metadata["circuit_depth"] == first.backend_metadata["circuit_depth"]
    assert second.backend_metadata["transpiled_depth"] == first.backend_metadata["transpiled_depth"]


def test_seeded_noisy_bell_pinned_baseline_exact() -> None:
    # Pinned BEFORE any production change for the U3b sandbox simulation move.
    # Later units must reproduce these values EXACTLY (not approximately).
    # Shots/seed mirror tests/test_execution.py seeded noisy Bell (1000 / 42),
    # and the template gates/noise were verified in Unit 1 capture to produce
    # identical counts/depths/noise_model to that inline circuit.
    code = TEMPLATES_CATALOG["noisy-bell-depolarizing"].qiskit_code
    config = ExecutionConfig(shots=1000, seed_simulator=42)

    first = ExecutionService.execute(code, config)
    second = ExecutionService.execute(code, config)

    expected_noise_metadata = NoiseMetadata(
        enabled=True,
        noise_instructions=["cx", "h"],
        noise_qubits=[],
        basis_gates=["cx", "h", "id", "rz", "sx"],
        summary="Local Aer NoiseModel active on instructions: cx, h.",
    )
    expected_noise_model = {
        "enabled": True,
        "noise_instructions": ["cx", "h"],
        "noise_qubits": [],
        "basis_gates": ["cx", "h", "id", "rz", "sx"],
        "summary": "Local Aer NoiseModel active on instructions: cx, h.",
    }

    assert first.status == ExecutionStatus.COMPLETE
    assert second.status == ExecutionStatus.COMPLETE
    assert first.raw_result == {"00": 491, "01": 23, "10": 14, "11": 472}
    assert first.noise_metadata == expected_noise_metadata
    assert first.noise_metadata.dump_dict() == expected_noise_model
    assert first.backend_metadata["noise_model"] == expected_noise_model
    assert first.backend_metadata["circuit_depth"] == 3
    assert first.backend_metadata["transpiled_depth"] == 3

    assert second.raw_result == first.raw_result
    assert second.noise_metadata == first.noise_metadata
    assert second.backend_metadata["noise_model"] == first.backend_metadata["noise_model"]
    assert second.backend_metadata["circuit_depth"] == first.backend_metadata["circuit_depth"]
    assert second.backend_metadata["transpiled_depth"] == first.backend_metadata["transpiled_depth"]


def test_template_catalog_codes_contain_no_repeat_or_power_attributes() -> None:
    # Parse each template's actual qiskit_code string (comments are not code
    # and are ignored by the parser) and reject repeat/power attribute use,
    # e.g. qc.repeat(...) or gate.power(...).
    for template_id, template in TEMPLATES_CATALOG.items():
        tree = ast.parse(template.qiskit_code)
        offenders = sorted(
            node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute) and node.attr in {"repeat", "power"}
        )
        assert offenders == [], f"template '{template_id}' contains repeat/power attribute(s): {offenders}"


def _run_runner_with_mocked_stdout(stdout: str) -> None:
    """Drive run_circuit_in_sandbox with a mocked child emitting the given stdout."""
    fake_proc = MagicMock()
    fake_proc.communicate.return_value = (stdout, "")
    fake_proc.returncode = 0
    fake_proc._handle = 0
    with patch("app.services.sandbox_runner.subprocess.Popen", return_value=fake_proc):
        run_circuit_in_sandbox("from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\n")


def _qpy_bytes(circuits) -> bytes:
    buffer = io.BytesIO()
    qpy.dump(circuits, buffer)
    return buffer.getvalue()


def _qpy_stdout(payload: bytes) -> str:
    return json.dumps({"ok": True, "qpy_b64": base64.b64encode(payload).decode("ascii"), "noise_model": None})


@pytest.mark.parametrize(
    ("case_name", "code"),
    [
        (
            "repeat_huge",
            "from qiskit import QuantumCircuit\n"
            "qc = QuantumCircuit(1, 1)\nqc.h(0)\nqc.measure(0, 0)\nqc = qc.repeat(10**9)\n",
        ),
        (
            "repeat_dynamic_pow",
            "from qiskit import QuantumCircuit\n"
            "n = pow(10, 9)\nqc = QuantumCircuit(1, 1)\nqc.h(0)\nqc.measure(0, 0)\nqc = qc.repeat(n)\n",
        ),
        (
            "repeat_nested_x30",
            "from qiskit import QuantumCircuit\n"
            "qc = QuantumCircuit(1)\nqc.h(0)\nfor _ in range(30):\n    qc = qc.repeat(2)\n",
        ),
        (
            "power_hgate_huge",
            "from qiskit import QuantumCircuit\nfrom qiskit.circuit.library import HGate\n"
            "qc = QuantumCircuit(1, 1)\nqc.append(HGate().power(10**9), [0])\nqc.measure(0, 0)\n",
        ),
    ],
)
def test_huge_repeat_and_power_factors_fail_safely_within_timeout(case_name: str, code: str) -> None:
    # Huge repeat/power factors must fail safely in the child (child timeout,
    # memory cap, or a construction error such as a non-unitary powered gate)
    # and the parent must regain control promptly. SandboxTimeoutError is a
    # subclass of SandboxExecutionError, so this covers both outcomes.
    # timeout_seconds is the child budget; the +3s slack is CI-tolerant headroom
    # for child spawn/kill overhead on slow runners (locally these cases return
    # at ~2.0s). Elapsed is reported in the assertion message on failure.
    timeout_seconds = 2.0
    slack_seconds = 3.0
    start = time.perf_counter()
    with pytest.raises(SandboxExecutionError):
        run_circuit_in_sandbox(code, timeout_seconds=timeout_seconds)
    elapsed_s = time.perf_counter() - start
    assert elapsed_s < timeout_seconds + slack_seconds, (
        f"case '{case_name}' elapsed={elapsed_s:.3f}s exceeded timeout {timeout_seconds}s + slack {slack_seconds}s"
    )


def test_expanded_inner_circuit_over_operation_cap_rejected_in_child() -> None:
    # Top-level size is 2 (one appended instruction + measure), but the appended
    # subcircuit expands to 6000 operations; the child expanded-size gate rejects it.
    code = (
        "from qiskit import QuantumCircuit\n"
        "inner = QuantumCircuit(1)\nfor _ in range(6000):\n    inner.h(0)\n"
        "qc = QuantumCircuit(1, 1)\nqc.append(inner.to_instruction(), [0])\nqc.measure(0, 0)\n"
    )
    timeout_seconds = 5.0
    start = time.perf_counter()
    with pytest.raises(SandboxExecutionError, match="at most 5000 operations"):
        run_circuit_in_sandbox(code, timeout_seconds=timeout_seconds)
    elapsed_s = time.perf_counter() - start
    assert elapsed_s < timeout_seconds + 3.0, (
        f"expanded-gate rejection elapsed={elapsed_s:.3f}s exceeded timeout {timeout_seconds}s + slack 3.0s"
    )


def test_small_repeat3_builds_in_sandbox_and_compose_pattern_executes() -> None:
    # A direct repeat(3) circuit builds in the sandbox under the expanded-size gate.
    build_code = "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1)\nqc.h(0)\nqc = qc.repeat(3)\n"
    qc, noise_model = run_circuit_in_sandbox(build_code, timeout_seconds=5.0)
    assert noise_model is None
    assert qc.num_qubits == 1
    assert qc.size() == 3

    # The compose pattern completes through ExecutionService with deterministic
    # counts. Direct repeat-gate execution on the parent simulator is deferred
    # to Unit 3 (transpile moves in-child there): Aer rejects untranspiled
    # repeat instructions in the parent today (spiked in Unit 2).
    compose_code = (
        "from qiskit import QuantumCircuit\n"
        "base = QuantumCircuit(1)\nbase.h(0)\n"
        "qc = QuantumCircuit(1, 1)\nqc.compose(base.repeat(3), qubits=[0])\nqc.measure(0, 0)\n"
    )
    result = ExecutionService.execute(compose_code, ExecutionConfig(shots=1000, seed_simulator=42))
    assert result.status == ExecutionStatus.COMPLETE
    assert result.raw_result == {"0": 1000}
    assert sum(result.raw_result.values()) == 1000


def test_small_power2_succeeds_through_execution_service() -> None:
    # XGate().power(2) is the identity (X^2 = I), so counts are deterministically all "0".
    code = (
        "from qiskit import QuantumCircuit\nfrom qiskit.circuit.library import XGate\n"
        "qc = QuantumCircuit(1, 1)\nqc.append(XGate().power(2), [0])\nqc.measure(0, 0)\n"
    )
    result = ExecutionService.execute(code, ExecutionConfig(shots=1000, seed_simulator=42))
    assert result.status == ExecutionStatus.COMPLETE
    assert result.raw_result == {"0": 1000}
    assert sum(result.raw_result.values()) == 1000


def test_unbound_parameter_circuit_builds_via_describe_path() -> None:
    # The child expanded-size gate must not break unbound-Parameter circuits on
    # the build-only describe path.
    code = (
        "from qiskit import QuantumCircuit\nfrom qiskit.circuit import Parameter\n"
        'theta = Parameter("theta")\nqc = QuantumCircuit(1, 1)\nqc.rx(theta, 0)\nqc.measure(0, 0)\n'
    )
    description, operations = describe_circuit_code(code)
    assert "RX(theta)" in description
    assert operations[0].name == "rx"


def test_runner_rejects_malformed_qpy_payloads() -> None:
    small = QuantumCircuit(1, 1)
    small.h(0)
    small.measure(0, 0)
    valid_bytes = _qpy_bytes(small)

    # Truncated real QPY.
    with pytest.raises(SandboxExecutionError, match="deserialize validated QPY"):
        _run_runner_with_mocked_stdout(_qpy_stdout(valid_bytes[: len(valid_bytes) // 2]))

    # Non-QPY bytes.
    with pytest.raises(SandboxExecutionError, match="deserialize validated QPY"):
        _run_runner_with_mocked_stdout(_qpy_stdout(b"definitely not a qpy payload"))

    # Wrong QPY version byte (offset 6, immediately after the 6-byte magic).
    # Constructed only when the current header layout matches that assumption.
    if len(valid_bytes) > 6 and valid_bytes[:6] == b"QISKIT":
        mutated = bytearray(valid_bytes)
        mutated[6] = 0xFF
        with pytest.raises(SandboxExecutionError, match="deserialize validated QPY"):
            _run_runner_with_mocked_stdout(_qpy_stdout(bytes(mutated)))

    # Empty circuit list.
    with pytest.raises(SandboxExecutionError, match="empty or invalid"):
        _run_runner_with_mocked_stdout(_qpy_stdout(_qpy_bytes([])))

    # More than one circuit.
    with pytest.raises(SandboxExecutionError, match="empty or invalid"):
        _run_runner_with_mocked_stdout(_qpy_stdout(_qpy_bytes([small, small])))

    # More than 20 qubits (post-load qubit check).
    too_wide = QuantumCircuit(21, 21)
    too_wide.h(0)
    too_wide.measure(0, 0)
    with pytest.raises(SandboxExecutionError, match="between 1 and 20 qubits"):
        _run_runner_with_mocked_stdout(_qpy_stdout(_qpy_bytes(too_wide)))

    # More than 5000 top-level operations (post-load operation check).
    too_many_ops = QuantumCircuit(1, 1)
    for _ in range(5001):
        too_many_ops.h(0)
    too_many_ops.measure(0, 0)
    with pytest.raises(SandboxExecutionError, match="at most 5000 operations"):
        _run_runner_with_mocked_stdout(_qpy_stdout(_qpy_bytes(too_many_ops)))

    # Decoded-length cap before qpy.load (defense in depth behind the stdout cap):
    # a small mocked stdout whose decoded bytes exceed the cap must be rejected
    # by size without ever reaching the QPY parser.
    small_stdout = _qpy_stdout(b"AAAA")
    oversized_decoded = b"x" * (MAX_WORKER_STDOUT_BYTES + 1)
    with patch("app.services.sandbox_runner.base64.b64decode", return_value=oversized_decoded):
        with pytest.raises(SandboxExecutionError, match="size limit"):
            _run_runner_with_mocked_stdout(small_stdout)


def _run_simulation_with_mocked_stdout(stdout: str) -> None:
    """Drive run_simulation_in_sandbox with a mocked child emitting the given stdout."""
    fake_proc = MagicMock()
    fake_proc.communicate.return_value = (stdout, "")
    fake_proc.returncode = 0
    fake_proc._handle = 0
    with patch("app.services.sandbox_runner.subprocess.Popen", return_value=fake_proc):
        run_simulation_in_sandbox(
            "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\n",
            shots=1000,
            seed_simulator=42,
            optimization_level=1,
        )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"shots": 0, "seed_simulator": 42, "optimization_level": 1},
        {"shots": 100001, "seed_simulator": 42, "optimization_level": 1},
        {"shots": True, "seed_simulator": 42, "optimization_level": 1},
        {"shots": "x", "seed_simulator": 42, "optimization_level": 1},
        {"shots": 1000, "seed_simulator": -1, "optimization_level": 1},
        {"shots": 1000, "seed_simulator": True, "optimization_level": 1},
        {"shots": 1000, "seed_simulator": 2147483648, "optimization_level": 1},
        {"shots": 1000, "seed_simulator": 42, "optimization_level": -1},
        {"shots": 1000, "seed_simulator": 42, "optimization_level": 4},
        {"shots": 1000, "seed_simulator": 42, "optimization_level": True},
    ],
)
def test_simulation_payload_validation_rejects_bad_shots_seed_and_opt_level(kwargs: dict) -> None:
    # Invalid simulate payloads are rejected in-child against schema bounds
    # (shots 1..100000, seed 0..2147483647, opt level 0..3; bool is not an int).
    with pytest.raises(SandboxExecutionError, match="Invalid"):
        run_simulation_in_sandbox(
            "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nqc.h(0)\nqc.measure(0, 0)\n",
            **kwargs,
        )


def test_simulation_counts_validator_rejects_lying_counts() -> None:
    # Valid counts pass, including spaces inside multi-register bitstring keys.
    assert _validate_simulation_counts({"00": 600, "11": 400}, shots=1000, num_clbits=2) == {"00": 600, "11": 400}
    assert _validate_simulation_counts({"0 0": 1000}, shots=1000, num_clbits=2) == {"0 0": 1000}

    bad_cases = [
        ({"00": 600, "11": 300}, 1000, 2),  # sum != shots
        ({"00": -1, "11": 1001}, 1000, 2),  # negative count
        ({"00": True, "11": 999}, 1000, 2),  # bool count
        ({0: 1000}, 1000, 2),  # non-string key (only reachable via direct call; JSON keys are strings)
        ({"000": 1, "001": 1, "010": 1, "011": 1, "100": 0}, 4, 3),  # 5 distinct keys > min(shots=4, 2**3)
        ({"02": 1000}, 1000, 2),  # bad key character
        ({"0": 1000}, 1000, 2),  # key length != num_clbits
        ("not-a-dict", 1000, 2),  # counts itself is not a dict
    ]
    for counts, shots, num_clbits in bad_cases:
        with pytest.raises(SandboxExecutionError, match="invalid simulation counts"):
            _validate_simulation_counts(counts, shots=shots, num_clbits=num_clbits)


def test_run_simulation_rejects_lying_counts_from_worker() -> None:
    bell = QuantumCircuit(2, 2)
    bell.h(0)
    bell.cx(0, 1)
    bell.measure([0, 1], [0, 1])
    valid_qpy_b64 = base64.b64encode(_qpy_bytes(bell)).decode("ascii")

    def simulation_stdout(counts) -> str:
        return json.dumps(
            {
                "ok": True,
                "qpy_b64": valid_qpy_b64,
                "noise_model": None,
                "counts": counts,
                "circuit_depth": 3,
                "transpiled_depth": 3,
                "elapsed_ms": 1.5,
                "measured": True,
            }
        )

    for lying_counts in ({"00": 600, "11": 300}, {"00": -1, "11": 1001}, {"00": True, "11": 999}, {"0x": 1000}):
        with pytest.raises(SandboxExecutionError, match="invalid simulation counts"):
            _run_simulation_with_mocked_stdout(simulation_stdout(lying_counts))


def test_direct_repeat_gate_circuit_fails_safely_in_child_simulation() -> None:
    # Direct repeat() gate circuits cannot run on the original qc (Aer rejects
    # untranspiled repeat instructions); the failure now surfaces from the child
    # with the existing plain-English simulator message shape. Running the
    # transpiled qc instead would risk Unit 1 pin drift and is out of scope.
    code = "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1)\nqc.h(0)\nqc = qc.repeat(3)\nqc.measure_all()\n"
    result = ExecutionService.execute(code, ExecutionConfig(shots=1000, seed_simulator=42))
    assert result.status == ExecutionStatus.FAILED
    assert result.raw_result is None
    assert "The local simulator could not run this circuit" in (result.error_message or "")
    # Plain-English repeat() guidance (U3b follow-up step 4), not raw Aer text.
    assert "repeat() block" in (result.error_message or "")
    assert "cannot run directly" in (result.error_message or "")
    assert "compose()" in (result.error_message or "")


def test_legitimate_20_qubit_measured_circuit_succeeds_under_limits() -> None:
    # Design spiked in Unit 3 (parent x2 fresh + in-child x2): H on qubit 0 only,
    # measure all 20 qubits; seeded counts are stable and pinned exactly below.
    code = "from qiskit import QuantumCircuit\nqc = QuantumCircuit(20, 20)\nqc.h(0)\nqc.measure(range(20), range(20))\n"
    start = time.perf_counter()
    result = ExecutionService.execute(code, ExecutionConfig(shots=1000, seed_simulator=42))
    elapsed_s = time.perf_counter() - start
    assert elapsed_s < 30.0, f"20-qubit seeded execution elapsed={elapsed_s:.3f}s exceeded generous 30s bound"
    assert result.status == ExecutionStatus.COMPLETE
    assert result.raw_result == {"00000000000000000000": 501, "00000000000000000001": 499}
    assert sum(result.raw_result.values()) == 1000
    assert result.backend_metadata["circuit_depth"] == 2
    assert result.backend_metadata["transpiled_depth"] == 2


def test_oversized_noisy_circuit_fails_safely_instead_of_hanging() -> None:
    # Noise is configured, but the appended subcircuit expands past the 5000-op
    # cap, so the child gate rejects it before noise serialization/simulation
    # instead of expanding or hanging in the simulator.
    code = (
        "from qiskit import QuantumCircuit\n"
        "from qiskit_aer.noise import NoiseModel, depolarizing_error\n"
        "inner = QuantumCircuit(1)\nfor _ in range(6000):\n    inner.h(0)\n"
        "qc = QuantumCircuit(1, 1)\nqc.append(inner.to_instruction(), [0])\nqc.measure(0, 0)\n"
        "noise_model = NoiseModel()\n"
        "noise_model.add_all_qubit_quantum_error(depolarizing_error(0.02, 1), ['h'])\n"
    )
    timeout_seconds = 10.0
    start = time.perf_counter()
    with pytest.raises(SandboxExecutionError, match="at most 5000 operations"):
        run_simulation_in_sandbox(
            code,
            shots=100,
            seed_simulator=42,
            optimization_level=1,
            timeout_seconds=timeout_seconds,
        )
    elapsed_s = time.perf_counter() - start
    assert elapsed_s < timeout_seconds + 3.0, (
        f"oversized noisy rejection elapsed={elapsed_s:.3f}s exceeded timeout {timeout_seconds}s + slack 3.0s"
    )


def test_repeat_composite_circuit_rejected_at_child_gate_under_byte_cap() -> None:
    # A repeat() composite appended as a single instruction has top-level size 2
    # and a tiny QPY payload (well under the byte cap), but expands to 6000
    # operations; the child expanded-size gate rejects it through the build-only
    # runner path before any QPY is returned.
    code = (
        "from qiskit import QuantumCircuit\n"
        "inner = QuantumCircuit(1)\ninner.h(0)\n"
        "qc = QuantumCircuit(1, 1)\nqc.append(inner.to_instruction().repeat(6000), [0])\nqc.measure(0, 0)\n"
    )
    timeout_seconds = 5.0
    start = time.perf_counter()
    with pytest.raises(SandboxExecutionError, match="at most 5000 operations"):
        run_circuit_in_sandbox(code, timeout_seconds=timeout_seconds)
    elapsed_s = time.perf_counter() - start
    assert elapsed_s < timeout_seconds + 3.0, (
        f"repeat-composite gate rejection elapsed={elapsed_s:.3f}s exceeded timeout {timeout_seconds}s + slack 3.0s"
    )


def test_platform_limits_advertised_for_current_os() -> None:
    # Evidence print for captured (-s) output: the exact advertised entry for
    # the platform this test process is running on.
    assert sys.platform in PLATFORM_LIMITS, (
        f"PLATFORM_LIMITS missing entry for sys.platform={sys.platform}: {sorted(PLATFORM_LIMITS)}"
    )
    entry = PLATFORM_LIMITS[sys.platform]
    print(f"PLATFORM_LIMITS[{sys.platform}] = {entry}", flush=True)

    expected_keys = {"wall_clock_timeout", "memory_cap", "cpu_cap", "env_scrubbing"}
    assert set(entry) == expected_keys, f"PLATFORM_LIMITS[{sys.platform}]={entry} keys != {sorted(expected_keys)}"

    joined = " ".join(entry.values())
    assert entry["wall_clock_timeout"].startswith("10s"), (
        f"PLATFORM_LIMITS[{sys.platform}]={entry} wall_clock_timeout must advertise the 10s budget"
    )

    mib = 1024 * 1024
    if sys.platform == "win32":
        expected_memory = f"{WINDOWS_MEMORY_LIMIT_BYTES // mib} MiB"
        assert "Win32 Job Object" in joined, f"PLATFORM_LIMITS[win32]={entry} must advertise the Job Object"
        assert expected_memory in entry["memory_cap"], (
            f"PLATFORM_LIMITS[win32]={entry} memory_cap must contain {expected_memory} from "
            f"WINDOWS_MEMORY_LIMIT_BYTES={WINDOWS_MEMORY_LIMIT_BYTES}"
        )
        assert "JOB_OBJECT_LIMIT_PROCESS_MEMORY" in entry["memory_cap"], (
            f"PLATFORM_LIMITS[win32]={entry} memory_cap missing JOB_OBJECT_LIMIT_PROCESS_MEMORY"
        )
        assert "kill-on-close" in joined, f"PLATFORM_LIMITS[win32]={entry} must advertise kill-on-close"
    elif sys.platform.startswith("linux"):
        assert "RLIMIT_AS" in entry["memory_cap"], f"PLATFORM_LIMITS[{sys.platform}]={entry} must advertise RLIMIT_AS"
        expected_headroom = f"{LINUX_MEMORY_HEADROOM_BYTES // mib} MiB"
        expected_minimum = f"{LINUX_MEMORY_MIN_BYTES // mib} MiB"
        assert expected_minimum in entry["memory_cap"], (
            f"PLATFORM_LIMITS[{sys.platform}]={entry} memory_cap must contain {expected_minimum} from "
            f"LINUX_MEMORY_MIN_BYTES={LINUX_MEMORY_MIN_BYTES}"
        )
        assert expected_headroom in entry["memory_cap"], (
            f"PLATFORM_LIMITS[{sys.platform}]={entry} memory_cap must contain {expected_headroom} from "
            f"LINUX_MEMORY_HEADROOM_BYTES={LINUX_MEMORY_HEADROOM_BYTES}"
        )
        assert "RLIMIT_CPU" in entry["cpu_cap"], f"PLATFORM_LIMITS[{sys.platform}]={entry} must advertise RLIMIT_CPU"
    elif sys.platform == "darwin":
        # Asserted only when actually running on macOS (never faked on CI legs).
        assert "RLIMIT_CPU" in entry["cpu_cap"], f"PLATFORM_LIMITS[darwin]={entry} must advertise RLIMIT_CPU"
        assert "Not OS-enforced" in entry["memory_cap"], (
            f"PLATFORM_LIMITS[darwin]={entry} must state RLIMIT_AS is not OS-enforced on macOS"
        )
    else:
        raise AssertionError(f"PLATFORM_LIMITS[{sys.platform}]={entry} unexpected platform")


def test_scrubbed_child_env_uses_runner_temp_home(monkeypatch: pytest.MonkeyPatch) -> None:
    # The runner must generate a per-spawn temp home for the scrubbed child so
    # user-cache resolution (e.g. transpiler plugin entry-point discovery)
    # cannot fall back to a literal ./~ under the child cwd. Parent HOME /
    # USERPROFILE values must never be inherited into the child env.
    monkeypatch.setenv("HOME", "sentinel-parent-home")
    monkeypatch.setenv("USERPROFILE", "sentinel-parent-userprofile")
    monkeypatch.setenv("QUANTUMUI_CANARY_SECRET", "canary-never-leak-step3")
    captured: dict[str, object] = {}
    fake_proc = MagicMock()
    fake_proc.communicate.return_value = ('{"ok": true}', "")
    fake_proc.returncode = 0
    fake_proc._handle = 0

    def fake_popen(args, **kwargs):
        captured["env"] = kwargs.get("env")
        return fake_proc

    with patch("app.services.sandbox_runner.subprocess.Popen", side_effect=fake_popen):
        with pytest.raises(SandboxExecutionError, match="did not return a serialized circuit"):
            run_circuit_in_sandbox("from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\n")

    env = captured["env"]
    assert isinstance(env, dict)
    assert "canary-never-leak-step3" not in env.values()
    assert env.get("HOME") not in (None, "sentinel-parent-home")
    temp_home = Path(str(env["HOME"]))
    assert temp_home.is_absolute()
    # TemporaryDirectory context has exited by now: the generated home is gone.
    assert not temp_home.exists()
    if sys.platform == "win32":
        assert env.get("USERPROFILE") == env["HOME"]
        assert str(env.get("APPDATA", "")).startswith(str(temp_home))
        assert str(env.get("LOCALAPPDATA", "")).startswith(str(temp_home))
        assert "sentinel-parent-userprofile" not in env.values()


def test_simulate_run_in_tmp_cwd_creates_no_literal_home_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Regression test for the literal ./~ created by scrubbed-child plugin
    # cache discovery: a real simulate-mode run (which primes transpile in the
    # scrubbed child) from a temp cwd must not create a ~ entry there.
    monkeypatch.chdir(tmp_path)
    code = "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nqc.h(0)\nqc.measure(0, 0)\n"
    result = ExecutionService.execute(code, ExecutionConfig(shots=100, seed_simulator=42))
    assert result.status == ExecutionStatus.COMPLETE
    assert not (tmp_path / "~").exists()
