from __future__ import annotations

import io
import json
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import types
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from qiskit import QuantumCircuit
from qiskit_aer.noise import NoiseModel, ReadoutError, depolarizing_error

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api import router as api_router
from app.main import app
from app.models.schemas import ExecutionConfig, ExecutionStatus
from app.services import sandbox_worker
from app.services.execution import (
    ExecutionService,
    build_circuit_and_noise_model,
    describe_circuit_code,
    describe_circuit_view_code,
)
from app.services.sandbox_contract import (
    MAX_SANDBOX_PAYLOAD_BYTES,
    SANDBOX_CONTRACT_VERSION,
    parse_execution_contract_json,
)
from app.services.sandbox_policy import LINUX_MEMORY_HEADROOM_BYTES, LINUX_MEMORY_MIN_BYTES
from app.services.store import ExperimentStore
from app.services.templates import TEMPLATES_CATALOG


def _sample_contract_dict(
    *,
    noisy: bool = False,
    measured: bool = True,
    counts: dict[str, int] | None = None,
    ok: bool = True,
    error: dict[str, str] | None = None,
) -> dict[str, Any]:
    if not ok:
        return {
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
                "qiskit_version": "2.6.1",
                "qiskit_aer_version": "0.18.0",
            },
            "error": error or {"error_type": "SandboxExecutionError", "message": "Execution failed."},
        }

    if measured:
        ops = [
            {
                "name": "h",
                "label": "Hadamard",
                "qubits": [0],
                "clbits": [],
                "parameters": [],
                "summary": "Hadamard on qubit 0.",
            },
            {
                "name": "cx",
                "label": "CNOT",
                "qubits": [0, 1],
                "clbits": [],
                "parameters": [],
                "summary": "CNOT with control qubit 0 and target qubit 1.",
            },
            {
                "name": "measure",
                "label": "Measure",
                "qubits": [0],
                "clbits": [0],
                "parameters": [],
                "summary": "Measure qubit 0 into classical bit 0.",
            },
            {
                "name": "measure",
                "label": "Measure",
                "qubits": [1],
                "clbits": [1],
                "parameters": [],
                "summary": "Measure qubit 1 into classical bit 1.",
            },
        ]
        num_clbits = 2
        default_counts = {"00": 491, "01": 23, "10": 14, "11": 472} if noisy else {"00": 512, "11": 512}
    else:
        ops = [
            {
                "name": "h",
                "label": "Hadamard",
                "qubits": [0],
                "clbits": [],
                "parameters": [],
                "summary": "Hadamard on qubit 0.",
            }
        ]
        num_clbits = 0
        default_counts = {}

    return {
        "schema_version": SANDBOX_CONTRACT_VERSION,
        "ok": True,
        "circuit_view": {
            "schema_version": SANDBOX_CONTRACT_VERSION,
            "num_qubits": 2 if measured else 1,
            "num_clbits": num_clbits,
            "description": "Circuit with 2 qubit(s) and 2 classical bit(s). Hadamard on qubit 0."
            if measured
            else "Circuit with 1 qubit(s) and 0 classical bit(s). Hadamard on qubit 0.",
            "operations": ops,
            "measured": measured,
        },
        "measured": measured,
        "counts": default_counts if counts is None else counts,
        "circuit_depth": 3 if measured else 1,
        "transpiled_depth": 3 if measured else 1,
        "elapsed_ms": 1.25,
        "noise_metadata": {
            "enabled": noisy,
            "noise_instructions": ["cx", "h"] if noisy else [],
            "noise_qubits": [],
            "basis_gates": ["cx", "h", "id", "rz", "sx"] if noisy else [],
            "summary": "Local Aer NoiseModel active on instructions: cx, h."
            if noisy
            else "Ideal noiseless local Aer simulation.",
        },
        "runtime": {
            "simulator": "aer_simulator",
            "qiskit_version": "2.6.1",
            "qiskit_aer_version": "0.18.0",
        },
        "error": None,
    }


def _make_fake_popen(
    *,
    stdout_bytes: bytes = b"",
    stderr_bytes: bytes = b"",
    returncode: int = 0,
    delay_seconds: float = 0.0,
) -> Any:
    """Return a fake subprocess.Popen object supporting bounded streaming reads & wait/kill."""

    class _FakeProc:
        def __init__(self) -> None:
            self.stdin = io.BytesIO()
            self.stdout = io.BytesIO(stdout_bytes)
            self.stderr = io.BytesIO(stderr_bytes)
            self.returncode: int | None = None
            self.killed = False
            self._finish_event = threading.Event()
            if delay_seconds <= 0.0:
                self.returncode = returncode
                self._finish_event.set()
            else:

                def _complete_later() -> None:
                    if not self._finish_event.wait(delay_seconds):
                        self.returncode = returncode
                        self._finish_event.set()

                threading.Thread(target=_complete_later, daemon=True).start()

        def poll(self) -> int | None:
            return self.returncode

        def wait(self, timeout: float | None = None) -> int:
            if not self._finish_event.wait(timeout=timeout):
                raise subprocess.TimeoutExpired(cmd=["docker", "run"], timeout=timeout or 0.0)
            return 0 if self.returncode is None else self.returncode

        def kill(self) -> None:
            self.killed = True
            self.returncode = -9
            self._finish_event.set()

    return _FakeProc()


def _make_broker_connect_fn(broker: Any) -> Any:
    """Connect BrokerClient directly to SandboxBroker over a real socket.socketpair()."""

    def _connect(timeout_seconds: float) -> socket.socket:
        client_sock, server_sock = socket.socketpair()
        client_sock.settimeout(timeout_seconds)
        server_sock.settimeout(timeout_seconds)
        threading.Thread(target=broker.handle_client_socket, args=(server_sock,), daemon=True).start()
        return client_sock

    return _connect


def test_circuit_metadata_helpers_build_views_and_noise_summaries() -> None:
    from app.services.circuit_metadata import (
        SIMULATOR_ID,
        build_circuit_view,
        build_noise_metadata,
        build_sandbox_noise_metadata,
        build_sandbox_runtime_versions,
        circuit_operations_from_view,
        noise_metadata_from_sandbox,
    )

    qc = QuantumCircuit(2, 2)
    qc.h(0)
    qc.cx(0, 1)
    qc.barrier()
    qc.measure([0, 1], [0, 1])

    view = build_circuit_view(qc)
    assert view.num_qubits == 2
    assert view.num_clbits == 2
    assert view.measured is True
    assert len(view.operations) == 4
    assert "Hadamard on qubit 0." in view.description
    assert "CNOT with control qubit 0 and target qubit 1." in view.description

    ops = circuit_operations_from_view(view)
    assert [op.name for op in ops] == ["h", "cx", "measure", "measure"]

    ideal_meta = build_noise_metadata(None)
    assert ideal_meta.enabled is False
    assert "Ideal noiseless" in ideal_meta.summary

    nm = NoiseModel()
    nm.add_all_qubit_quantum_error(depolarizing_error(0.02, 1), ["h"])
    nm.add_all_qubit_readout_error(ReadoutError([[0.95, 0.05], [0.05, 0.95]]))
    sandbox_noise = build_sandbox_noise_metadata(nm)
    assert sandbox_noise.enabled is True
    assert "h" in sandbox_noise.noise_instructions
    assert "measure" in sandbox_noise.noise_instructions
    assert "measurement readout" in sandbox_noise.summary

    roundtripped = noise_metadata_from_sandbox(sandbox_noise)
    assert roundtripped.enabled is True
    assert roundtripped.noise_instructions == list(sandbox_noise.noise_instructions)

    runtime = build_sandbox_runtime_versions()
    assert runtime.simulator == SIMULATOR_ID
    assert runtime.qiskit_version != "unknown"
    assert runtime.qiskit_aer_version != "unknown"


class _FakeResourceModule(types.ModuleType):
    RLIMIT_CPU = 0
    RLIMIT_AS = 9
    RLIM_INFINITY = -1

    def __init__(
        self,
        *,
        fail_cpu: bool = False,
        fail_as: bool = False,
        verify_cpu_override: tuple[int, int] | None = None,
        verify_as_override: tuple[int, int] | None = None,
    ) -> None:
        super().__init__("resource")
        self._fail_cpu = fail_cpu
        self._fail_as = fail_as
        self._verify_cpu_override = verify_cpu_override
        self._verify_as_override = verify_as_override
        self.limits: dict[int, tuple[int, int]] = {
            self.RLIMIT_CPU: (self.RLIM_INFINITY, self.RLIM_INFINITY),
            self.RLIMIT_AS: (self.RLIM_INFINITY, self.RLIM_INFINITY),
        }

    def getrlimit(self, resource_id: int) -> tuple[int, int]:
        if resource_id == self.RLIMIT_CPU and self._verify_cpu_override is not None:
            return self._verify_cpu_override
        if resource_id == self.RLIMIT_AS and self._verify_as_override is not None:
            return self._verify_as_override
        return self.limits[resource_id]

    def setrlimit(self, resource_id: int, limits: tuple[int, int]) -> None:
        if resource_id == self.RLIMIT_CPU and self._fail_cpu:
            raise OSError("RLIMIT_CPU blocked")
        if resource_id == self.RLIMIT_AS and self._fail_as:
            raise OSError("RLIMIT_AS blocked")
        self.limits[resource_id] = limits


def test_worker_linux_limits_fail_closed_when_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sandbox_worker.sys, "platform", "win32")
    sandbox_worker._apply_posix_resource_limits(10.0, LINUX_MEMORY_HEADROOM_BYTES, require_linux_limits=False)
    with pytest.raises(RuntimeError, match="Linux"):
        sandbox_worker._apply_posix_resource_limits(10.0, LINUX_MEMORY_HEADROOM_BYTES, require_linux_limits=True)

    monkeypatch.setattr(sandbox_worker.sys, "platform", "darwin")
    monkeypatch.setitem(sys.modules, "resource", _FakeResourceModule())
    with pytest.raises(RuntimeError, match="Linux"):
        sandbox_worker._apply_posix_resource_limits(10.0, LINUX_MEMORY_HEADROOM_BYTES, require_linux_limits=True)

    monkeypatch.setattr(sandbox_worker.sys, "platform", "linux")
    monkeypatch.setattr(sandbox_worker, "_read_linux_vmsize_bytes", lambda: None)
    monkeypatch.setitem(sys.modules, "resource", _FakeResourceModule())
    with pytest.raises(RuntimeError, match="VmSize"):
        sandbox_worker._apply_posix_resource_limits(10.0, LINUX_MEMORY_HEADROOM_BYTES, require_linux_limits=True)

    vmsize = 1_500_000_000
    monkeypatch.setattr(sandbox_worker, "_read_linux_vmsize_bytes", lambda: vmsize)
    monkeypatch.setitem(sys.modules, "resource", _FakeResourceModule(fail_cpu=True))
    with pytest.raises(RuntimeError, match="RLIMIT_CPU"):
        sandbox_worker._apply_posix_resource_limits(10.0, LINUX_MEMORY_HEADROOM_BYTES, require_linux_limits=True)

    monkeypatch.setitem(sys.modules, "resource", _FakeResourceModule(fail_as=True))
    with pytest.raises(RuntimeError, match="RLIMIT_AS"):
        sandbox_worker._apply_posix_resource_limits(10.0, LINUX_MEMORY_HEADROOM_BYTES, require_linux_limits=True)

    monkeypatch.setitem(sys.modules, "resource", _FakeResourceModule(verify_cpu_override=(-1, -1)))
    with pytest.raises(RuntimeError, match="RLIMIT_CPU"):
        sandbox_worker._apply_posix_resource_limits(10.0, LINUX_MEMORY_HEADROOM_BYTES, require_linux_limits=True)

    monkeypatch.setitem(sys.modules, "resource", _FakeResourceModule(verify_as_override=(-1, -1)))
    with pytest.raises(RuntimeError, match="RLIMIT_AS"):
        sandbox_worker._apply_posix_resource_limits(10.0, LINUX_MEMORY_HEADROOM_BYTES, require_linux_limits=True)

    ok_res = _FakeResourceModule()
    monkeypatch.setitem(sys.modules, "resource", ok_res)
    sandbox_worker._apply_posix_resource_limits(10.0, LINUX_MEMORY_HEADROOM_BYTES, require_linux_limits=True)
    assert ok_res.limits[ok_res.RLIMIT_CPU] == (10, 10)
    expected_as = max(LINUX_MEMORY_MIN_BYTES, vmsize + LINUX_MEMORY_HEADROOM_BYTES)
    assert ok_res.limits[ok_res.RLIMIT_AS] == (expected_as, expected_as)


def test_entrypoint_runtime_protection_checks_fail_closed() -> None:
    from sandbox import entrypoint

    with pytest.raises(entrypoint.SandboxProtectionError, match="Linux"):
        entrypoint._verify_container_runtime_protections(
            platform="win32",
            ids=(10001, 10001, 10001, 10001),
            probe_readonly_fn=lambda _p: True,
            probe_tmp_writable_fn=lambda: True,
        )

    with pytest.raises(entrypoint.SandboxProtectionError, match="10001"):
        entrypoint._verify_container_runtime_protections(
            platform="linux",
            ids=(0, 0, 0, 0),
            probe_readonly_fn=lambda _p: True,
            probe_tmp_writable_fn=lambda: True,
        )

    with pytest.raises(entrypoint.SandboxProtectionError, match="read-only"):
        entrypoint._verify_container_runtime_protections(
            platform="linux",
            ids=(10001, 10001, 10001, 10001),
            probe_readonly_fn=lambda _p: False,
            probe_tmp_writable_fn=lambda: True,
        )

    with pytest.raises(entrypoint.SandboxProtectionError, match="tmpfs"):
        entrypoint._verify_container_runtime_protections(
            platform="linux",
            ids=(10001, 10001, 10001, 10001),
            probe_readonly_fn=lambda _p: True,
            probe_tmp_writable_fn=lambda: False,
        )

    entrypoint._verify_container_runtime_protections(
        platform="linux",
        ids=(10001, 10001, 10001, 10001),
        probe_readonly_fn=lambda _p: True,
        probe_tmp_writable_fn=lambda: True,
    )


def test_entrypoint_executes_worker_and_emits_json_only_contract() -> None:
    from sandbox import entrypoint

    noisy_code = TEMPLATES_CATALOG["noisy-bell-depolarizing"].qiskit_code
    req_bytes = json.dumps(
        {
            "schema_version": SANDBOX_CONTRACT_VERSION,
            "code": noisy_code,
            "simulate": True,
            "shots": 1000,
            "seed_simulator": 42,
            "optimization_level": 1,
            "timeout_seconds": 10.0,
            "max_qubits": 20,
            "max_operations": 5000,
        }
    ).encode("utf-8")

    output_json = entrypoint.execute_entrypoint_request(
        req_bytes,
        verify_protections=False,
        require_linux_limits=False,
    )
    contract = parse_execution_contract_json(output_json, shots=1000)
    assert contract.ok is True
    assert contract.measured is True
    assert contract.counts == {"00": 491, "01": 23, "10": 14, "11": 472}
    assert contract.circuit_depth == 3
    assert contract.transpiled_depth == 3
    assert contract.noise_metadata is not None
    assert contract.noise_metadata.enabled is True
    assert list(contract.noise_metadata.noise_instructions) == ["cx", "h"]
    assert contract.circuit_view is not None
    assert contract.circuit_view.num_qubits == 2
    assert "qpy_b64" not in output_json
    assert "QISKIT" not in output_json
    assert "default_quantum_errors" not in output_json
    assert "kraus" not in output_json.lower()

    fake_proc = MagicMock()
    fake_proc.communicate.return_value = (
        json.dumps({"ok": False, "error_type": "SandboxProtectionError", "error": "RLIMIT_AS failed"}),
        "",
    )
    fake_proc.returncode = entrypoint.PROTECTION_FAILURE_EXIT_CODE
    with patch("sandbox.entrypoint.subprocess.Popen", return_value=fake_proc):
        with pytest.raises(entrypoint.SandboxProtectionError, match="RLIMIT_AS"):
            entrypoint.execute_entrypoint_request(
                req_bytes,
                verify_protections=False,
                require_linux_limits=True,
            )

    view_req: dict[str, Any] = {
        "schema_version": SANDBOX_CONTRACT_VERSION,
        "code": noisy_code,
        "simulate": False,
        "shots": None,
        "seed_simulator": None,
        "optimization_level": None,
        "timeout_seconds": 10.0,
        "max_qubits": 20,
        "max_operations": 5000,
    }
    view_output = entrypoint.execute_entrypoint_request(
        json.dumps(view_req).encode("utf-8"),
        verify_protections=False,
        require_linux_limits=False,
    )
    view_contract = parse_execution_contract_json(view_output, shots=None)
    assert view_contract.ok is True
    assert view_contract.counts == {}
    assert view_contract.circuit_view is not None
    assert view_contract.circuit_view.num_qubits == 2
    assert "Hadamard" in view_contract.circuit_view.description


def test_default_local_mode_works_without_docker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.container_runner import load_sandbox_config

    monkeypatch.delenv("QUANTUMUI_SANDBOX_MODE", raising=False)
    monkeypatch.setenv("QUANTUMUI_SANDBOX_BROKER_SOCKET", "/nonexistent/broker.sock")

    config = load_sandbox_config()
    assert config.mode == "local"

    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["sandbox_mode"] == "local"

    with patch("app.services.execution.run_simulation_in_container") as mock_container_sim:
        result = ExecutionService.execute(
            TEMPLATES_CATALOG["coin-flipper"].qiskit_code,
            ExecutionConfig(shots=100, seed_simulator=42),
        )
        assert result.status == ExecutionStatus.COMPLETE
        assert result.raw_result is not None
        assert sum(result.raw_result.values()) == 100
        mock_container_sim.assert_not_called()


def test_invalid_sandbox_config_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.container_runner import SandboxUnavailableError, load_sandbox_config

    monkeypatch.setenv("QUANTUMUI_SANDBOX_MODE", "unsupported_mode")
    with pytest.raises(SandboxUnavailableError, match="QUANTUMUI_SANDBOX_MODE"):
        load_sandbox_config()

    monkeypatch.setenv("QUANTUMUI_SANDBOX_MODE", "container")
    monkeypatch.setenv("QUANTUMUI_SANDBOX_BROKER_SOCKET", "relative/path.sock")
    with pytest.raises(SandboxUnavailableError, match="absolute"):
        load_sandbox_config()

    monkeypatch.setenv("QUANTUMUI_SANDBOX_BROKER_SOCKET", "/" + "a" * 105 + ".sock")
    with pytest.raises(SandboxUnavailableError, match="100"):
        load_sandbox_config()


def test_explicit_container_mode_end_to_end_via_broker_socketpair(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.container_runner import SandboxUnavailableError, run_contract_in_container
    from sandbox.broker import SandboxBroker

    monkeypatch.setenv("QUANTUMUI_SANDBOX_MODE", "container")
    monkeypatch.setenv("QUANTUMUI_SANDBOX_BROKER_SOCKET", "/run/quantumui-sandbox/broker.sock")

    rm_calls: list[list[str]] = []
    run_calls: list[list[str]] = []
    next_contract: list[dict[str, Any]] = [_sample_contract_dict(noisy=True, measured=True)]

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[1:3] == ["info", "--format"]:
            return subprocess.CompletedProcess(
                cmd, 0, stdout='{"MemoryLimit": true, "SwapLimit": true, "PidsLimit": true}', stderr=""
            )
        if cmd[1:3] == ["image", "inspect"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="10001:10001\n", stderr="")
        if cmd[1:3] == ["rm", "-f"]:
            rm_calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        raise AssertionError(f"Unexpected docker command: {cmd}")

    def fake_popen(cmd: list[str], **_kwargs: Any) -> Any:
        run_calls.append(cmd)
        payload = json.dumps(next_contract[0]).encode("utf-8")
        return _make_fake_popen(stdout_bytes=payload, returncode=0)

    broker = SandboxBroker(
        image="quantumui-sandbox-worker:test",
        docker_bin="/usr/bin/docker",
        run_fn=fake_run,
        popen_factory=fake_popen,
    )
    connect_fn = _make_broker_connect_fn(broker)

    with (
        patch("app.services.container_runner._default_connect_fn", return_value=connect_fn),
        patch("app.services.execution.run_simulation_in_sandbox") as mock_local_sim,
        patch("app.services.execution.run_circuit_in_sandbox") as mock_local_build,
    ):
        # 1. Noisy Bell execution through container broker.
        noisy_code = TEMPLATES_CATALOG["noisy-bell-depolarizing"].qiskit_code
        result, view = ExecutionService.execute_with_view(
            noisy_code,
            ExecutionConfig(shots=1000, seed_simulator=42),
        )
        assert result.status == ExecutionStatus.COMPLETE
        assert result.raw_result == {"00": 491, "01": 23, "10": 14, "11": 472}
        assert result.noise_metadata.enabled is True
        assert result.noise_metadata.noise_instructions == ["cx", "h"]
        assert result.backend_metadata["circuit_depth"] == 3
        assert result.backend_metadata["transpiled_depth"] == 3
        assert view is not None
        assert view.num_qubits == 2
        assert len(run_calls) == 1
        assert len(rm_calls) == 1
        assert "--network" in run_calls[0] and "none" in run_calls[0]
        assert "--read-only" in run_calls[0]
        mock_local_sim.assert_not_called()
        mock_local_build.assert_not_called()

        # 2. Describe view / code in container mode (simulate=False, empty counts).
        next_contract[0] = _sample_contract_dict(noisy=False, measured=True, counts={})
        desc, ops = describe_circuit_code(TEMPLATES_CATALOG["quantum-link"].qiskit_code)
        assert "Hadamard" in desc
        assert len(ops) == 4
        mock_local_build.assert_not_called()

        # 3. Unmeasured circuit returns FAILED alongside circuit_view.
        next_contract[0] = _sample_contract_dict(noisy=False, measured=False, counts={})
        unmeasured_res, unmeasured_view = ExecutionService.execute_with_view(
            "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1)\nqc.h(0)\n",
            ExecutionConfig(shots=128),
        )
        assert unmeasured_res.status == ExecutionStatus.FAILED
        assert "measurement" in (unmeasured_res.error_message or "").lower()
        assert unmeasured_view is not None
        assert unmeasured_view.num_qubits == 1

        # 4. Direct build_circuit_and_noise_model refuses host QPY deserialization in container mode.
        with pytest.raises(SandboxUnavailableError, match="container sandbox mode"):
            build_circuit_and_noise_model(TEMPLATES_CATALOG["coin-flipper"].qiskit_code)
        mock_local_build.assert_not_called()

        # 5. FastAPI /health and /v1/experiments/{id}/execute succeed in container mode.
        next_contract[0] = _sample_contract_dict(noisy=False, measured=True, counts={"00": 512, "11": 512})
        with tempfile.TemporaryDirectory() as tmpdir:
            original_store = api_router.store
            api_router.store = ExperimentStore(storage_dir=Path(tmpdir))
            try:
                with TestClient(app) as client:
                    assert client.get("/health").json()["sandbox_mode"] == "container"
                    next_contract[0] = _sample_contract_dict(noisy=False, measured=True, counts={})
                    created = client.post("/v1/experiments", json={"template_id": "quantum-link"})
                    assert created.status_code == 201
                    exp_id = created.json()["experiment_id"]

                    next_contract[0] = _sample_contract_dict(noisy=False, measured=True, counts={"00": 512, "11": 512})
                    executed = client.post(
                        f"/v1/experiments/{exp_id}/execute",
                        json={"execution_config": {"shots": 1024, "seed_simulator": 42}},
                    )
                    assert executed.status_code == 200
                    assert executed.json()["execution_result"]["status"] == "Complete"
                    assert executed.json()["execution_result"]["raw_result"] == {"00": 512, "11": 512}
            finally:
                api_router.store = original_store

        # Direct contract call smoke check.
        next_contract[0] = _sample_contract_dict(noisy=False, measured=True, counts={"00": 512, "11": 512})
        direct = run_contract_in_container(
            TEMPLATES_CATALOG["quantum-link"].qiskit_code,
            simulate=True,
            shots=1024,
            seed_simulator=42,
            optimization_level=1,
            connect_fn=connect_fn,
        )
        assert direct.ok is True
        mock_local_sim.assert_not_called()
        mock_local_build.assert_not_called()


def test_unavailable_broker_and_runtime_fail_closed_with_no_silent_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.container_runner import SandboxUnavailableError, _connect_unix_socket
    from sandbox.broker import SandboxBroker, SandboxBrokerError

    # Missing AF_UNIX (as on Windows Python 3.11) fails closed cleanly on both client and broker.
    # Scope the patch so socket.AF_UNIX is restored before TestClient/asyncio creates its self-pipe on Linux.
    with monkeypatch.context() as mp:
        mp.delattr(socket, "AF_UNIX", raising=False)
        with pytest.raises(SandboxUnavailableError, match="AF_UNIX"):
            _connect_unix_socket("/run/quantumui-sandbox/broker.sock", timeout_seconds=1.0)

        broker_no_af = SandboxBroker(image="quantumui-sandbox-worker:test", docker_bin="/usr/bin/docker")
        with pytest.raises(SandboxBrokerError, match="AF_UNIX"):
            broker_no_af.serve_unix_socket()

    monkeypatch.setenv("QUANTUMUI_SANDBOX_MODE", "container")
    monkeypatch.setenv("QUANTUMUI_SANDBOX_BROKER_SOCKET", "/run/quantumui-sandbox/missing.sock")

    def _refused(_timeout: float) -> socket.socket:
        raise SandboxUnavailableError("Container sandbox broker socket is unreachable.")

    with (
        patch("app.services.container_runner._default_connect_fn", return_value=_refused),
        patch("app.services.execution.run_simulation_in_sandbox") as mock_local_sim,
        patch("app.services.execution.run_circuit_in_sandbox") as mock_local_build,
    ):
        with pytest.raises(SandboxUnavailableError):
            ExecutionService.execute(TEMPLATES_CATALOG["coin-flipper"].qiskit_code, ExecutionConfig(shots=64))
        with pytest.raises(SandboxUnavailableError):
            describe_circuit_view_code(TEMPLATES_CATALOG["coin-flipper"].qiskit_code)
        with pytest.raises(SandboxUnavailableError):
            describe_circuit_code(TEMPLATES_CATALOG["coin-flipper"].qiskit_code)

        with tempfile.TemporaryDirectory() as tmpdir:
            original_store = api_router.store
            api_router.store = ExperimentStore(storage_dir=Path(tmpdir))
            try:
                from app.models.schemas import ExperimentRecord

                seed_record = ExperimentRecord(
                    prompt_text="Create a coin flip",
                    template_id="coin-flipper",
                    generated_code=TEMPLATES_CATALOG["coin-flipper"].qiskit_code,
                )
                api_router.store.save(seed_record)
                exp_id = str(seed_record.experiment_id)

                with TestClient(app) as client:
                    # Prompt create fails closed with 503 instead of falling back.
                    resp_create = client.post("/v1/experiments", json={"prompt_text": "Create a Bell state"})
                    assert resp_create.status_code == 503
                    assert resp_create.json()["title"] == "Execution Sandbox Unavailable"

                    resp_val = client.post(
                        f"/v1/experiments/{exp_id}/validate",
                        json={"code": TEMPLATES_CATALOG["coin-flipper"].qiskit_code},
                    )
                    assert resp_val.status_code == 503
                    assert resp_val.json()["title"] == "Execution Sandbox Unavailable"
                    # An unchecked edit is never saved as checked.
                    assert api_router.store.get(seed_record.experiment_id).validation_report is None

                    resp_exec = client.post(
                        f"/v1/experiments/{exp_id}/execute",
                        json={"execution_config": {"shots": 64}},
                    )
                    assert resp_exec.status_code == 503
                    assert resp_exec.json()["title"] == "Execution Sandbox Unavailable"
            finally:
                api_router.store = original_store

        mock_local_sim.assert_not_called()
        mock_local_build.assert_not_called()

    # Broker with missing docker binary or failing image inspect returns unavailable -> SandboxUnavailableError.
    from app.services.container_runner import run_contract_in_container

    broker_no_docker = SandboxBroker(image="quantumui-sandbox-worker:test", docker_bin=None, which_fn=lambda _n: None)
    with pytest.raises(SandboxUnavailableError, match="Docker"):
        run_contract_in_container(
            TEMPLATES_CATALOG["coin-flipper"].qiskit_code,
            simulate=True,
            shots=64,
            seed_simulator=1,
            optimization_level=1,
            connect_fn=_make_broker_connect_fn(broker_no_docker),
        )

    def _missing_image_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[1:3] == ["info", "--format"]:
            return subprocess.CompletedProcess(
                cmd, 0, stdout='{"MemoryLimit": true, "SwapLimit": true, "PidsLimit": true}', stderr=""
            )
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="Error: No such image")

    broker_no_image = SandboxBroker(
        image="quantumui-sandbox-worker:missing",
        docker_bin="/usr/bin/docker",
        run_fn=_missing_image_run,
    )
    with pytest.raises(SandboxUnavailableError, match="image"):
        run_contract_in_container(
            TEMPLATES_CATALOG["coin-flipper"].qiskit_code,
            simulate=True,
            shots=64,
            seed_simulator=1,
            optimization_level=1,
            connect_fn=_make_broker_connect_fn(broker_no_image),
        )

    # Broker concurrency admission cap (max_concurrent=1) rejects overlapping second request immediately.
    started = threading.Event()
    release = threading.Event()

    def _ok_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[1:3] == ["info", "--format"]:
            return subprocess.CompletedProcess(
                cmd, 0, stdout='{"MemoryLimit": true, "SwapLimit": true, "PidsLimit": true}', stderr=""
            )
        if cmd[1:3] == ["image", "inspect"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="10001:10001\n", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    def _blocking_popen(cmd: list[str], **_kwargs: Any) -> Any:
        started.set()
        release.wait(timeout=5.0)
        return _make_fake_popen(
            stdout_bytes=json.dumps(_sample_contract_dict(counts={"00": 32, "11": 32})).encode("utf-8")
        )

    busy_broker = SandboxBroker(
        image="quantumui-sandbox-worker:test",
        docker_bin="/usr/bin/docker",
        max_concurrent=1,
        run_fn=_ok_run,
        popen_factory=_blocking_popen,
    )
    busy_connect = _make_broker_connect_fn(busy_broker)
    first_result: list[Any] = []

    def _run_first() -> None:
        first_result.append(
            run_contract_in_container(
                TEMPLATES_CATALOG["quantum-link"].qiskit_code,
                simulate=True,
                shots=64,
                seed_simulator=1,
                optimization_level=1,
                connect_fn=busy_connect,
            )
        )

    t = threading.Thread(target=_run_first)
    t.start()
    try:
        assert started.wait(timeout=3.0)
        with pytest.raises(SandboxUnavailableError, match="busy|capacity"):
            run_contract_in_container(
                TEMPLATES_CATALOG["quantum-link"].qiskit_code,
                simulate=True,
                shots=64,
                seed_simulator=1,
                optimization_level=1,
                connect_fn=busy_connect,
            )
    finally:
        release.set()
        t.join(timeout=5.0)
    assert len(first_result) == 1 and first_result[0].ok is True


def test_oversized_response_rejected_while_reading_streaming() -> None:
    from app.services.container_runner import SandboxUnavailableError, run_contract_in_container
    from sandbox.broker import MAX_BROKER_REQUEST_BYTES, SandboxBroker

    bytes_sent = 0
    peer_aborted = threading.Event()
    total_to_attempt = 20 * 1024 * 1024  # 20 MiB (> 10 MiB cap)

    def _oversized_connect(timeout_seconds: float) -> socket.socket:
        client_sock, server_sock = socket.socketpair()
        client_sock.settimeout(timeout_seconds)
        server_sock.settimeout(timeout_seconds)

        def _stream_oversized() -> None:
            nonlocal bytes_sent
            try:
                # Drain client request first.
                while server_sock.recv(65_536):
                    pass
                chunk = b"x" * 65_536
                while bytes_sent < total_to_attempt:
                    server_sock.sendall(chunk)
                    bytes_sent += len(chunk)
            except OSError:
                peer_aborted.set()
            finally:
                server_sock.close()

        threading.Thread(target=_stream_oversized, daemon=True).start()
        return client_sock

    with pytest.raises(SandboxUnavailableError, match="exceeded"):
        run_contract_in_container(
            TEMPLATES_CATALOG["coin-flipper"].qiskit_code,
            simulate=True,
            shots=64,
            seed_simulator=1,
            optimization_level=1,
            connect_fn=_oversized_connect,
        )

    # Confirm the client aborted DURING receipt instead of buffering all 20 MiB.
    assert bytes_sent < 12 * 1024 * 1024, f"Expected streaming abort near 10 MiB, peer sent {bytes_sent} bytes"
    assert MAX_SANDBOX_PAYLOAD_BYTES == 10 * 1024 * 1024

    # Broker also rejects oversized client requests during receipt.
    # Send exactly MAX_BROKER_REQUEST_BYTES + 1 so Linux AF_UNIX delivers the error envelope cleanly
    # without issuing ECONNRESET for unread trailing bytes on close.
    broker = SandboxBroker(image="quantumui-sandbox-worker:test", docker_bin="/usr/bin/docker")
    client_sock, server_sock = socket.socketpair()
    server_thread = threading.Thread(target=broker.handle_client_socket, args=(server_sock,), daemon=True)
    server_thread.start()
    try:
        try:
            client_sock.sendall(b"a" * (MAX_BROKER_REQUEST_BYTES + 1))
            client_sock.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        raw_resp = b""
        while True:
            part = client_sock.recv(65_536)
            if not part:
                break
            raw_resp += part
    finally:
        client_sock.close()
        server_thread.join(timeout=5.0)
    envelope = json.loads(raw_resp.decode("utf-8"))
    assert envelope["status"] == "unavailable"
    assert "exceeded" in envelope["broker_error"]["message"].lower()


@pytest.mark.parametrize(
    "raw_response",
    [
        b"",
        b'{"protocol_version": "1.0.0", "status": "completed"',
        b"\xff\xfe",
        json.dumps(
            {
                "protocol_version": "1.0.0",
                "status": "completed",
                "contract": {**_sample_contract_dict(counts={"00": 32, "11": 32}), "qpy_b64": "AAAA"},
                "broker_error": None,
            }
        ).encode("utf-8"),
        json.dumps(
            {
                "protocol_version": "1.0.0",
                "status": "completed",
                "contract": {**_sample_contract_dict(counts={"00": 32, "11": 32}), "noise_model": {}},
                "broker_error": None,
            }
        ).encode("utf-8"),
        json.dumps(
            {
                "protocol_version": "1.0.0",
                "status": "completed",
                "contract": _sample_contract_dict(counts={"00": 10, "11": 10}),  # sum 20 != 64 shots
                "broker_error": None,
            }
        ).encode("utf-8"),
        json.dumps(
            {
                "protocol_version": "1.0.0",
                "status": "completed",
                "contract": _sample_contract_dict(counts={"00": 32, "11": 32}),
                "broker_error": None,
                "unexpected": 1,
            }
        ).encode("utf-8"),
        b'{"protocol_version": "1.0.0", "status": "completed", "contract": {"elapsed_ms": NaN}, "broker_error": null}',
    ],
)
def test_invalid_incomplete_json_and_contract_violations_rejected(raw_response: bytes) -> None:
    from app.services.container_runner import SandboxUnavailableError, run_contract_in_container

    def _static_connect(timeout_seconds: float) -> socket.socket:
        client_sock, server_sock = socket.socketpair()
        client_sock.settimeout(timeout_seconds)
        server_sock.settimeout(timeout_seconds)

        def _reply() -> None:
            try:
                while server_sock.recv(65_536):
                    pass
                if raw_response:
                    server_sock.sendall(raw_response)
                server_sock.shutdown(socket.SHUT_WR)
            except OSError:
                pass
            finally:
                server_sock.close()

        threading.Thread(target=_reply, daemon=True).start()
        return client_sock

    with pytest.raises(SandboxUnavailableError):
        run_contract_in_container(
            TEMPLATES_CATALOG["quantum-link"].qiskit_code,
            simulate=True,
            shots=64,
            seed_simulator=1,
            optimization_level=1,
            connect_fn=_static_connect,
        )


def test_timeout_and_oom_trigger_explicit_container_cleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    from sandbox.broker import SandboxBroker

    monkeypatch.setenv("QUANTUMUI_SANDBOX_MODE", "container")
    monkeypatch.setenv("QUANTUMUI_SANDBOX_BROKER_SOCKET", "/run/quantumui-sandbox/broker.sock")

    rm_calls: list[list[str]] = []
    procs: list[Any] = []

    def _ok_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[1:3] == ["info", "--format"]:
            return subprocess.CompletedProcess(
                cmd, 0, stdout='{"MemoryLimit": true, "SwapLimit": true, "PidsLimit": true}', stderr=""
            )
        if cmd[1:3] == ["image", "inspect"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="10001:10001\n", stderr="")
        if cmd[1:3] == ["rm", "-f"]:
            rm_calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        raise AssertionError(f"Unexpected docker command: {cmd}")

    # 1. Timeout kills process and explicitly runs `docker rm -f <container_name>`.
    def _hanging_popen(cmd: list[str], **_kwargs: Any) -> Any:
        proc = _make_fake_popen(stdout_bytes=b"", delay_seconds=5.0)
        procs.append(proc)
        return proc

    timeout_broker = SandboxBroker(
        image="quantumui-sandbox-worker:test",
        docker_bin="/usr/bin/docker",
        timeout_seconds=0.15,
        run_fn=_ok_run,
        popen_factory=_hanging_popen,
    )
    start = time.perf_counter()
    with patch(
        "app.services.container_runner._default_connect_fn", return_value=_make_broker_connect_fn(timeout_broker)
    ):
        res = ExecutionService.execute(
            TEMPLATES_CATALOG["coin-flipper"].qiskit_code,
            ExecutionConfig(shots=64),
        )
    elapsed = time.perf_counter() - start
    assert elapsed < 3.0
    assert res.status == ExecutionStatus.FAILED
    assert "timed out" in (res.error_message or "").lower()
    assert procs[0].killed is True
    assert len(rm_calls) == 1
    assert rm_calls[0][1:3] == ["rm", "-f"]
    assert rm_calls[0][3].startswith("quantumui-sbx-")

    # 2. OOM kill (exit code 137) fails safely with memory message AND runs `docker rm -f`.
    oom_broker = SandboxBroker(
        image="quantumui-sandbox-worker:test",
        docker_bin="/usr/bin/docker",
        run_fn=_ok_run,
        popen_factory=lambda _cmd, **_kw: _make_fake_popen(stdout_bytes=b"", returncode=137),
    )
    with patch("app.services.container_runner._default_connect_fn", return_value=_make_broker_connect_fn(oom_broker)):
        oom_res = ExecutionService.execute(
            TEMPLATES_CATALOG["coin-flipper"].qiskit_code,
            ExecutionConfig(shots=64),
        )
    assert oom_res.status == ExecutionStatus.FAILED
    assert "memory limit" in (oom_res.error_message or "").lower()
    assert len(rm_calls) == 2


def test_missing_runtime_protections_rejected() -> None:
    from app.services.container_runner import (
        SandboxUnavailableError,
        _validate_unix_socket_stat,
        run_contract_in_container,
    )
    from sandbox.broker import (
        SandboxBroker,
        SandboxBrokerError,
        build_docker_run_command,
        validate_docker_run_policy,
    )
    from sandbox.entrypoint import PROTECTION_FAILURE_EXIT_CODE

    valid_cmd = build_docker_run_command("/usr/bin/docker", "quantumui-sandbox-worker:test", "quantumui-sbx-abc123")
    validate_docker_run_policy(valid_cmd, expected_image="quantumui-sandbox-worker:test")

    # Removing or weakening any required flag or adding mounts/privileged/overrides is rejected.
    bad_cmds: list[list[str]] = [
        [arg for arg in valid_cmd if arg != "--read-only"],
        [arg for arg in valid_cmd if arg != "--rm"],
        [*valid_cmd[:-1], "-v", "/var/run/docker.sock:/var/run/docker.sock", valid_cmd[-1]],
        [*valid_cmd[:-1], "--mount", "type=bind,src=/,dst=/host", valid_cmd[-1]],
        [*valid_cmd[:-1], "--privileged", valid_cmd[-1]],
        [*valid_cmd[:-1], "--cap-add", "SYS_ADMIN", valid_cmd[-1]],
        [*valid_cmd[:-1], "-e", "SECRET=1", valid_cmd[-1]],
        [*valid_cmd, "sh", "-c", "id"],
        [arg if arg != "10001:10001" else "0:0" for arg in valid_cmd],
        [arg if arg != "none" else "bridge" for arg in valid_cmd],
        [arg if arg != "64" else "1024" for arg in valid_cmd],
    ]
    for bad in bad_cmds:
        with pytest.raises(SandboxBrokerError):
            validate_docker_run_policy(bad, expected_image="quantumui-sandbox-worker:test")

    # Broker rejects world-accessible socket mode and invalid image tags.
    with pytest.raises(SandboxBrokerError, match="world"):
        SandboxBroker(image="quantumui-sandbox-worker:test", socket_mode=0o666)
    with pytest.raises(SandboxBrokerError, match="image"):
        SandboxBroker(image="alpine; rm -rf /")

    # Broker rejects arbitrary client fields (image, mounts, flags, command, env).
    broker = SandboxBroker(image="quantumui-sandbox-worker:test", docker_bin="/usr/bin/docker")
    for extra_key, extra_val in [
        ("image", "ubuntu:latest"),
        ("mounts", ["/:/host"]),
        ("flags", ["--privileged"]),
        ("command", ["sh"]),
        ("env", {"SECRET": "1"}),
    ]:
        bad_req = {
            "protocol_version": "1.0.0",
            "code": "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\n",
            "simulate": False,
            "shots": None,
            "seed_simulator": None,
            "optimization_level": None,
            extra_key: extra_val,
        }
        resp = json.loads(broker.handle_request_bytes(json.dumps(bad_req).encode("utf-8")).decode("utf-8"))
        assert resp["status"] == "unavailable"
        assert resp["broker_error"]["code"] == "invalid_request"

    # Broker rejects Docker daemon reporting missing cgroup MemoryLimit / SwapLimit / PidsLimit.
    for info_json in (
        '{"MemoryLimit": false, "SwapLimit": true, "PidsLimit": true}',
        '{"MemoryLimit": true, "SwapLimit": false, "PidsLimit": true}',
        '{"MemoryLimit": true, "SwapLimit": true, "PidsLimit": false}',
    ):
        bad_daemon_broker = SandboxBroker(
            image="quantumui-sandbox-worker:test",
            docker_bin="/usr/bin/docker",
            run_fn=lambda cmd, _j=info_json, **_kw: subprocess.CompletedProcess(cmd, 0, stdout=_j, stderr=""),
        )
        with pytest.raises(SandboxUnavailableError, match="protection|limit|cgroup"):
            run_contract_in_container(
                TEMPLATES_CATALOG["coin-flipper"].qiskit_code,
                simulate=True,
                shots=64,
                seed_simulator=1,
                optimization_level=1,
                connect_fn=_make_broker_connect_fn(bad_daemon_broker),
            )

    # Broker rejects worker image configured as root instead of 10001:10001.
    def _root_image_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[1:3] == ["info", "--format"]:
            return subprocess.CompletedProcess(
                cmd, 0, stdout='{"MemoryLimit": true, "SwapLimit": true, "PidsLimit": true}', stderr=""
            )
        return subprocess.CompletedProcess(cmd, 0, stdout="0:0\n", stderr="")

    root_img_broker = SandboxBroker(
        image="quantumui-sandbox-worker:root",
        docker_bin="/usr/bin/docker",
        run_fn=_root_image_run,
    )
    with pytest.raises(SandboxUnavailableError, match="10001:10001"):
        run_contract_in_container(
            TEMPLATES_CATALOG["coin-flipper"].qiskit_code,
            simulate=True,
            shots=64,
            seed_simulator=1,
            optimization_level=1,
            connect_fn=_make_broker_connect_fn(root_img_broker),
        )

    # Container exiting with code 2 (SandboxProtectionError) fails closed as SandboxUnavailableError.
    def _ok_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[1:3] == ["info", "--format"]:
            return subprocess.CompletedProcess(
                cmd, 0, stdout='{"MemoryLimit": true, "SwapLimit": true, "PidsLimit": true}', stderr=""
            )
        if cmd[1:3] == ["image", "inspect"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="10001:10001\n", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    prot_fail_broker = SandboxBroker(
        image="quantumui-sandbox-worker:test",
        docker_bin="/usr/bin/docker",
        run_fn=_ok_run,
        popen_factory=lambda _cmd, **_kw: _make_fake_popen(
            stdout_bytes=b"",
            stderr_bytes=b"SandboxProtectionError: RLIMIT_AS failed\n",
            returncode=PROTECTION_FAILURE_EXIT_CODE,
        ),
    )
    with pytest.raises(SandboxUnavailableError, match="RLIMIT_AS|protection"):
        run_contract_in_container(
            TEMPLATES_CATALOG["coin-flipper"].qiskit_code,
            simulate=True,
            shots=64,
            seed_simulator=1,
            optimization_level=1,
            connect_fn=_make_broker_connect_fn(prot_fail_broker),
        )

    # Runner Unix socket stat validation rejects world-writable sockets and non-sockets.
    fake_stat_world = MagicMock(st_mode=stat.S_IFSOCK | 0o666)
    with pytest.raises(SandboxUnavailableError, match="world-writable"):
        _validate_unix_socket_stat(fake_stat_world, "/run/quantumui-sandbox/broker.sock")

    fake_stat_regular = MagicMock(st_mode=stat.S_IFREG | 0o600)
    with pytest.raises(SandboxUnavailableError, match="Unix-domain socket"):
        _validate_unix_socket_stat(fake_stat_regular, "/run/quantumui-sandbox/broker.sock")

    _validate_unix_socket_stat(MagicMock(st_mode=stat.S_IFSOCK | 0o600), "/run/quantumui-sandbox/broker.sock")
    _validate_unix_socket_stat(MagicMock(st_mode=stat.S_IFSOCK | 0o660), "/run/quantumui-sandbox/broker.sock")
