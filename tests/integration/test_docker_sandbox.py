"""Real Linux Docker container integration tests for Option C sandbox isolation.

Enforced in CI (`sandbox-integration` job on `ubuntu-latest`).
CRITICAL: These tests MUST NEVER skip when Docker or the worker image is unavailable;
any missing prerequisite or weakened isolation property fails the suite loudly.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api import router as api_router
from app.main import app
from app.models.schemas import ExecutionConfig, ExecutionStatus
from app.services.sandbox_contract import SANDBOX_CONTRACT_VERSION, parse_execution_contract_json
from app.services.store import ExperimentStore
from app.services.templates import TEMPLATES_CATALOG
from sandbox.broker import (
    BROKER_PROTOCOL_VERSION,
    CONTAINER_NAME_PREFIX,
    SandboxBroker,
    build_docker_run_command,
)

pytestmark = pytest.mark.container_integration

DEFAULT_CI_WORKER_IMAGE = "quantumui-sandbox-worker:ci"


def _require_linux_docker_and_image() -> tuple[str, str]:
    """Fail loudly (never skip) if Linux, Docker daemon, or worker image is missing."""
    if not sys.platform.startswith("linux"):
        pytest.fail(f"container_integration tests require Linux (got sys.platform={sys.platform!r}).")

    docker_bin = shutil.which("docker")
    if not docker_bin:
        pytest.fail("Docker CLI is not installed or not on PATH; sandbox-integration cannot pass without Docker.")

    info = subprocess.run(  # noqa: S603
        [docker_bin, "info", "--format", "{{json .}}"],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if info.returncode != 0:
        pytest.fail(f"Docker daemon is unavailable (exit {info.returncode}): {info.stderr.strip()}")

    image = os.getenv("QUANTUMUI_SANDBOX_IMAGE", DEFAULT_CI_WORKER_IMAGE).strip() or DEFAULT_CI_WORKER_IMAGE
    inspect = subprocess.run(  # noqa: S603
        [docker_bin, "image", "inspect", "--format", "{{.Config.User}}", image],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if inspect.returncode != 0:
        pytest.fail(
            f"Sandbox worker image '{image}' is not built locally. "
            f"Build it with `docker build -f backend/sandbox/Dockerfile -t {image} .`. "
            f"stderr={inspect.stderr.strip()}"
        )
    assert inspect.stdout.strip() == "10001:10001", f"Worker image user must be 10001:10001, got {inspect.stdout!r}"
    return docker_bin, image


def _run_policy_probe(
    docker_bin: str, image: str, python_code: str, *, timeout: float = 15.0
) -> subprocess.CompletedProcess[str]:
    """Run an in-container Python probe under the EXACT broker hardening policy flags."""
    container_name = f"{CONTAINER_NAME_PREFIX}probe-{uuid.uuid4().hex[:12]}"
    base_cmd = build_docker_run_command(docker_bin, image, container_name)
    # Insert --entrypoint python right before the image argument while keeping every policy flag verbatim.
    probe_cmd = [*base_cmd[:-1], "--entrypoint", "python", image, "-I", "-c", python_code]
    try:
        return subprocess.run(  # noqa: S603
            probe_cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    finally:
        subprocess.run(  # noqa: S603
            [docker_bin, "rm", "-f", container_name],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )


def _list_managed_containers(docker_bin: str) -> list[str]:
    ps = subprocess.run(  # noqa: S603
        [docker_bin, "ps", "-a", "--filter", f"name={CONTAINER_NAME_PREFIX}", "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    return [line.strip() for line in ps.stdout.splitlines() if line.strip()]


@pytest.fixture(scope="module")
def live_broker() -> Iterator[tuple[str, str, Path]]:
    """Start a real host SandboxBroker on a 0o600 AF_UNIX socket for module tests."""
    docker_bin, image = _require_linux_docker_and_image()
    sock_dir = Path(tempfile.mkdtemp(prefix="qsbx-", dir="/tmp"))  # noqa: S108
    os.chmod(sock_dir, 0o700)
    sock_path = sock_dir / "broker.sock"

    broker = SandboxBroker(
        socket_path=str(sock_path),
        image=image,
        max_concurrent=2,
        timeout_seconds=10.0,
        socket_mode=0o600,
        docker_bin=docker_bin,
    )
    ready = threading.Event()
    server_errors: list[BaseException] = []

    def _serve() -> None:
        try:
            broker.serve_unix_socket(ready_event=ready)
        except BaseException as exc:  # pragma: no cover - surfaced by fixture assertion
            server_errors.append(exc)
            ready.set()

    thread = threading.Thread(target=_serve, daemon=True)
    thread.start()
    assert ready.wait(timeout=5.0), "Host SandboxBroker failed to bind Unix-domain socket within 5s."
    if server_errors:
        pytest.fail(f"Host SandboxBroker failed to start: {server_errors[0]}")

    try:
        yield docker_bin, image, sock_path
    finally:
        broker.stop()
        thread.join(timeout=5.0)
        shutil.rmtree(sock_dir, ignore_errors=True)


def test_container_ideal_and_noisy_bell_seeded_determinism(
    live_broker: tuple[str, str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.execution import ExecutionService

    docker_bin, _image, sock_path = live_broker
    monkeypatch.setenv("QUANTUMUI_SANDBOX_MODE", "container")
    monkeypatch.setenv("QUANTUMUI_SANDBOX_BROKER_SOCKET", str(sock_path))

    # 1. Seeded ideal coin-flipper exact counts & depths.
    coin_code = TEMPLATES_CATALOG["coin-flipper"].qiskit_code
    coin_1 = ExecutionService.execute(coin_code, ExecutionConfig(shots=1000, seed_simulator=42))
    coin_2 = ExecutionService.execute(coin_code, ExecutionConfig(shots=1000, seed_simulator=42))
    assert coin_1.status == ExecutionStatus.COMPLETE
    assert coin_1.raw_result == {"0": 514, "1": 486}
    assert coin_2.raw_result == coin_1.raw_result
    assert coin_1.backend_metadata["circuit_depth"] == 2
    assert coin_1.backend_metadata["transpiled_depth"] == 2
    assert coin_1.noise_metadata.enabled is False

    # 2. Ideal Bell state through FastAPI HTTP endpoint in container mode.
    with tempfile.TemporaryDirectory() as tmpdir:
        original_store = api_router.store
        api_router.store = ExperimentStore(storage_dir=Path(tmpdir))
        try:
            with TestClient(app) as client:
                health = client.get("/health")
                assert health.status_code == 200
                assert health.json()["sandbox_mode"] == "container"

                created = client.post("/v1/experiments", json={"template_id": "quantum-link"})
                assert created.status_code == 201
                exp_id = created.json()["experiment_id"]

                executed = client.post(
                    f"/v1/experiments/{exp_id}/execute",
                    json={"execution_config": {"shots": 1000, "seed_simulator": 42}},
                )
                assert executed.status_code == 200
                body = executed.json()
                assert body["execution_result"]["status"] == "Complete"
                raw = body["execution_result"]["raw_result"]
                assert set(raw.keys()) == {"00", "11"}
                assert sum(raw.values()) == 1000
                assert body["execution_result"]["backend_metadata"]["circuit_depth"] == 3
                assert body["execution_result"]["backend_metadata"]["transpiled_depth"] == 3
        finally:
            api_router.store = original_store

    # 3. Seeded noisy Bell state exact counts, depths, and noise metadata.
    noisy_code = TEMPLATES_CATALOG["noisy-bell-depolarizing"].qiskit_code
    noisy_1 = ExecutionService.execute(noisy_code, ExecutionConfig(shots=1000, seed_simulator=42))
    noisy_2 = ExecutionService.execute(noisy_code, ExecutionConfig(shots=1000, seed_simulator=42))
    assert noisy_1.status == ExecutionStatus.COMPLETE
    assert noisy_1.raw_result == {"00": 491, "01": 23, "10": 14, "11": 472}
    assert noisy_2.raw_result == noisy_1.raw_result
    assert noisy_1.backend_metadata["circuit_depth"] == 3
    assert noisy_1.backend_metadata["transpiled_depth"] == 3
    assert noisy_1.noise_metadata.enabled is True
    assert noisy_1.noise_metadata.noise_instructions == ["cx", "h"]
    assert noisy_1.noise_metadata.basis_gates == ["cx", "h", "id", "rz", "sx"]
    assert _list_managed_containers(docker_bin) == []


def test_container_20_qubit_run_succeeds_under_limits(
    live_broker: tuple[str, str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.execution import ExecutionService

    docker_bin, _image, sock_path = live_broker
    monkeypatch.setenv("QUANTUMUI_SANDBOX_MODE", "container")
    monkeypatch.setenv("QUANTUMUI_SANDBOX_BROKER_SOCKET", str(sock_path))

    code = "from qiskit import QuantumCircuit\nqc = QuantumCircuit(20, 20)\nqc.h(0)\nqc.measure(range(20), range(20))\n"
    result = ExecutionService.execute(code, ExecutionConfig(shots=1000, seed_simulator=42))
    assert result.status == ExecutionStatus.COMPLETE
    assert result.raw_result == {"00000000000000000000": 501, "00000000000000000001": 499}
    assert result.backend_metadata["circuit_depth"] == 2
    assert result.backend_metadata["transpiled_depth"] == 2
    assert _list_managed_containers(docker_bin) == []


def test_container_rejects_oversized_and_expanded_op_circuits(
    live_broker: tuple[str, str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.execution import ExecutionService

    docker_bin, _image, sock_path = live_broker
    monkeypatch.setenv("QUANTUMUI_SANDBOX_MODE", "container")
    monkeypatch.setenv("QUANTUMUI_SANDBOX_BROKER_SOCKET", str(sock_path))

    # Dynamic >20 qubits.
    over_qubits = "from qiskit import QuantumCircuit\nn = 25\nqc = QuantumCircuit(n, n)\nqc.h(0)\nqc.measure(0, 0)\n"
    res_q = ExecutionService.execute(over_qubits, ExecutionConfig(shots=64))
    assert res_q.status == ExecutionStatus.FAILED
    assert "between 1 and 20 qubits" in (res_q.error_message or "")

    # >5000 top-level ops.
    over_ops = (
        "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\n"
        "for _ in range(5100):\n    qc.h(0)\nqc.measure(0, 0)\n"
    )
    res_ops = ExecutionService.execute(over_ops, ExecutionConfig(shots=64))
    assert res_ops.status == ExecutionStatus.FAILED
    assert "at most 5000 operations" in (res_ops.error_message or "")

    # Expanded subcircuit >5000 ops hidden inside 1 appended instruction.
    expanded_ops = (
        "from qiskit import QuantumCircuit\n"
        "inner = QuantumCircuit(1)\nfor _ in range(6000):\n    inner.h(0)\n"
        "qc = QuantumCircuit(1, 1)\nqc.append(inner.to_instruction(), [0])\nqc.measure(0, 0)\n"
    )
    res_exp = ExecutionService.execute(expanded_ops, ExecutionConfig(shots=64))
    assert res_exp.status == ExecutionStatus.FAILED
    assert "at most 5000 operations" in (res_exp.error_message or "")
    assert _list_managed_containers(docker_bin) == []


def test_container_enforces_non_root_readonly_network_and_minimal_image(
    live_broker: tuple[str, str, Path],
) -> None:
    docker_bin, image, _sock_path = live_broker

    probe = """
import errno, importlib.util, json, os, pathlib, socket

status = {}
for line in pathlib.Path('/proc/self/status').read_text().splitlines():
    if ':' in line:
        k, v = line.split(':', 1)
        status[k.strip()] = v.strip()

ro_errors = {}
for target in ('/probe_ro.txt', '/app/probe_ro.txt'):
    try:
        with open(target, 'w') as f:
            f.write('nope')
        ro_errors[target] = 'WRITABLE'
    except OSError as exc:
        ro_errors[target] = exc.errno

tmp_ok = False
p = pathlib.Path('/tmp/probe_ok.txt')
p.write_text('ok')
tmp_ok = p.read_text() == 'ok'
p.unlink()

ifaces = []
for line in pathlib.Path('/proc/net/dev').read_text().splitlines()[2:]:
    if ':' in line:
        ifaces.append(line.split(':', 1)[0].strip())

net_blocked = False
try:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(1.0)
    s.connect(('1.1.1.1', 80))
    s.close()
except OSError:
    net_blocked = True

excluded_present = [
    path for path in (
        '/app/app/main.py',
        '/app/app/api',
        '/app/app/services/store.py',
        '/app/sandbox/broker.py',
        '/app/frontend',
        '/app/data',
    )
    if pathlib.Path(path).exists()
]

print(json.dumps({
    'uid': os.getuid(),
    'euid': os.geteuid(),
    'gid': os.getgid(),
    'egid': os.getegid(),
    'cap_eff': status.get('CapEff'),
    'no_new_privs': status.get('NoNewPrivs'),
    'ro_errors': ro_errors,
    'erofs': errno.EROFS,
    'tmp_ok': tmp_ok,
    'ifaces': ifaces,
    'net_blocked': net_blocked,
    'excluded_present': excluded_present,
    'fastapi_installed': importlib.util.find_spec('fastapi') is not None,
    'uvicorn_installed': importlib.util.find_spec('uvicorn') is not None,
}))
"""
    proc = _run_policy_probe(docker_bin, image, probe)
    assert proc.returncode == 0, f"Probe failed: stderr={proc.stderr}"
    data: dict[str, Any] = json.loads(proc.stdout)
    assert data["uid"] == 10001
    assert data["euid"] == 10001
    assert data["gid"] == 10001
    assert data["egid"] == 10001
    assert data["cap_eff"] == "0000000000000000"
    assert data["no_new_privs"] == "1"
    assert data["ro_errors"]["/probe_ro.txt"] == data["erofs"]
    assert data["ro_errors"]["/app/probe_ro.txt"] == data["erofs"]
    assert data["tmp_ok"] is True
    assert data["ifaces"] == ["lo"]
    assert data["net_blocked"] is True
    assert data["excluded_present"] == []
    assert data["fastapi_installed"] is False
    assert data["uvicorn_installed"] is False


def test_container_enforces_pid_tmpfs_and_memory_limits(
    live_broker: tuple[str, str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.execution import ExecutionService

    docker_bin, image, sock_path = live_broker

    # 1. Verify cgroup pids.max=64, tmpfs size=64m + ENOSPC, and memory.max=1g / swap.max=0.
    limits_probe = """
import errno, json, os, pathlib, threading

def read_first(paths):
    for p in paths:
        path = pathlib.Path(p)
        if path.exists():
            return path.read_text().strip()
    return None

pids_max = read_first(['/sys/fs/cgroup/pids.max', '/sys/fs/cgroup/pids/pids.max'])
mem_max = read_first(['/sys/fs/cgroup/memory.max', '/sys/fs/cgroup/memory/memory.limit_in_bytes'])
swap_max = read_first(['/sys/fs/cgroup/memory.swap.max'])

st = os.statvfs('/tmp')
tmp_bytes = st.f_blocks * st.f_frsize

tmp_enospc = False
try:
    with open('/tmp/fill.bin', 'wb') as f:
        chunk = b'0' * (1024 * 1024)
        for _ in range(70):
            f.write(chunk)
except OSError as exc:
    tmp_enospc = exc.errno == errno.ENOSPC

pid_exhausted = False
gate = threading.Event()
threads = []
try:
    for _ in range(96):
        t = threading.Thread(target=gate.wait, args=(5.0,), daemon=True)
        t.start()
        threads.append(t)
except (OSError, RuntimeError):
    pid_exhausted = True
finally:
    gate.set()
    for t in threads:
        t.join(timeout=1.0)

print(json.dumps({
    'pids_max': pids_max,
    'mem_max': mem_max,
    'swap_max': swap_max,
    'tmp_bytes': tmp_bytes,
    'tmp_enospc': tmp_enospc,
    'pid_exhausted': pid_exhausted,
}))
"""
    proc = _run_policy_probe(docker_bin, image, limits_probe, timeout=20.0)
    assert proc.returncode == 0, f"Limits probe failed: stderr={proc.stderr}"
    data: dict[str, Any] = json.loads(proc.stdout)
    assert data["pids_max"] == "64"
    assert data["mem_max"] == str(1024 * 1024 * 1024)
    if data["swap_max"] is not None:
        assert data["swap_max"] == "0"
    assert data["tmp_bytes"] == 64 * 1024 * 1024
    assert data["tmp_enospc"] is True
    assert data["pid_exhausted"] is True

    # 2. Memory blowup inside Qiskit execution fails safely under RLIMIT_AS / cgroup 1g without breaking broker.
    monkeypatch.setenv("QUANTUMUI_SANDBOX_MODE", "container")
    monkeypatch.setenv("QUANTUMUI_SANDBOX_BROKER_SOCKET", str(sock_path))
    blowup_code = (
        "from qiskit import QuantumCircuit\n"
        "qc = QuantumCircuit(1, 1)\n"
        "blob = 'a' * (700 * 1024 * 1024)\n"
        "qc.h(0)\n"
        "qc.measure(0, 0)\n"
    )
    res = ExecutionService.execute(blowup_code, ExecutionConfig(shots=64))
    assert res.status == ExecutionStatus.FAILED
    assert res.raw_result is None
    assert _list_managed_containers(docker_bin) == []


def test_container_timeout_triggers_explicit_cleanup(
    live_broker: tuple[str, str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.execution import ExecutionService

    docker_bin, image, _module_sock = live_broker
    sock_dir = Path(tempfile.mkdtemp(prefix="qsbx-to-", dir="/tmp"))  # noqa: S108
    os.chmod(sock_dir, 0o700)
    sock_path = sock_dir / "broker.sock"

    # Dedicated short-timeout broker (2.5s) to exercise real timeout kill + `docker rm -f` quickly.
    short_broker = SandboxBroker(
        socket_path=str(sock_path),
        image=image,
        max_concurrent=1,
        timeout_seconds=2.5,
        socket_mode=0o600,
        docker_bin=docker_bin,
    )
    ready = threading.Event()
    thread = threading.Thread(target=short_broker.serve_unix_socket, kwargs={"ready_event": ready}, daemon=True)
    thread.start()
    assert ready.wait(timeout=5.0)

    try:
        monkeypatch.setenv("QUANTUMUI_SANDBOX_MODE", "container")
        monkeypatch.setenv("QUANTUMUI_SANDBOX_BROKER_SOCKET", str(sock_path))
        runaway = (
            "from qiskit import QuantumCircuit\n"
            "qc = QuantumCircuit(1, 1)\n"
            "for _ in range(10**9):\n"
            "    pass\n"
            "qc.h(0)\n"
            "qc.measure(0, 0)\n"
        )
        start = time.perf_counter()
        result = ExecutionService.execute(runaway, ExecutionConfig(shots=64))
        elapsed = time.perf_counter() - start
        assert result.status == ExecutionStatus.FAILED
        assert result.raw_result is None
        assert "timed out" in (result.error_message or "").lower()
        assert elapsed < 10.0, f"Timed-out container took too long to terminate: {elapsed:.2f}s"
        assert _list_managed_containers(docker_bin) == []
    finally:
        short_broker.stop()
        thread.join(timeout=5.0)
        shutil.rmtree(sock_dir, ignore_errors=True)


def test_container_distinct_ids_and_no_cross_request_state(
    live_broker: tuple[str, str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.execution import ExecutionService

    docker_bin, image, sock_path = live_broker

    # 1. Two consecutive containers have distinct hostnames/container IDs and isolated /tmp.
    p1 = _run_policy_probe(
        docker_bin,
        image,
        "import pathlib, socket; pathlib.Path('/tmp/cross_req.txt').write_text('secret'); print(socket.gethostname())",
    )
    p2 = _run_policy_probe(
        docker_bin,
        image,
        "import json, pathlib, socket; "
        "print(json.dumps({'host': socket.gethostname(), 'exists': pathlib.Path('/tmp/cross_req.txt').exists()}))",
    )
    assert p1.returncode == 0 and p2.returncode == 0
    host1 = p1.stdout.strip()
    data2 = json.loads(p2.stdout)
    assert host1 and data2["host"]
    assert host1 != data2["host"], "Each request must execute in a distinct disposable container."
    assert data2["exists"] is False, "No /tmp state may survive across container requests."

    # 2. Through the live broker + ExecutionService, Python state from run 1 is invisible to run 2.
    monkeypatch.setenv("QUANTUMUI_SANDBOX_MODE", "container")
    monkeypatch.setenv("QUANTUMUI_SANDBOX_BROKER_SOCKET", str(sock_path))
    run1 = ExecutionService.execute(
        "from qiskit import QuantumCircuit\ncross_request_canary = 42\nqc = QuantumCircuit(1, 1)\nqc.h(0)\nqc.measure(0, 0)\n",
        ExecutionConfig(shots=64, seed_simulator=1),
    )
    assert run1.status == ExecutionStatus.COMPLETE
    run2 = ExecutionService.execute(
        "from qiskit import QuantumCircuit\nval = cross_request_canary\nqc = QuantumCircuit(1, 1)\nqc.h(0)\nqc.measure(0, 0)\n",
        ExecutionConfig(shots=64, seed_simulator=1),
    )
    assert run2.status == ExecutionStatus.FAILED
    assert "NameError" in (run2.error_message or "")
    assert _list_managed_containers(docker_bin) == []


def test_container_and_broker_emit_json_only_contract_without_qpy_or_noise_bytes(
    live_broker: tuple[str, str, Path],
) -> None:
    docker_bin, image, sock_path = live_broker
    noisy_code = TEMPLATES_CATALOG["noisy-bell-depolarizing"].qiskit_code

    # 1. Inspect raw container stdout directly under the exact broker policy.
    container_name = f"{CONTAINER_NAME_PREFIX}json-{uuid.uuid4().hex[:12]}"
    cmd = build_docker_run_command(docker_bin, image, container_name)
    entrypoint_req = json.dumps(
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
    try:
        raw_proc = subprocess.run(  # noqa: S603
            cmd,
            input=entrypoint_req,
            capture_output=True,
            timeout=15.0,
            check=False,
        )
    finally:
        subprocess.run(  # noqa: S603
            [docker_bin, "rm", "-f", container_name],
            capture_output=True,
            timeout=5.0,
            check=False,
        )

    assert raw_proc.returncode == 0, f"Container exited {raw_proc.returncode}: {raw_proc.stderr!r}"
    contract = parse_execution_contract_json(raw_proc.stdout, shots=1000)
    assert contract.ok is True
    assert contract.counts == {"00": 491, "01": 23, "10": 14, "11": 472}

    raw_lower = raw_proc.stdout.lower()
    for forbidden in (
        b"qpy_b64",
        b"qiskit",
        b"noise_model",
        b"default_quantum_errors",
        b"local_quantum_errors",
        b"kraus",
    ):
        # Note: runtime.qiskit_version contains the key name "qiskit_version", so check exact QPY magic separately.
        if forbidden == b"qiskit":
            assert b"QISKIT" not in raw_proc.stdout
            continue
        assert forbidden not in raw_lower, f"Forbidden binary/reconstructable marker {forbidden!r} leaked in stdout"

    # 2. Inspect raw broker Unix-domain socket response bytes directly.
    af_unix: int | None = getattr(socket, "AF_UNIX", None)
    assert af_unix is not None
    broker_req = json.dumps(
        {
            "protocol_version": BROKER_PROTOCOL_VERSION,
            "code": noisy_code,
            "simulate": True,
            "shots": 1000,
            "seed_simulator": 42,
            "optimization_level": 1,
        }
    ).encode("utf-8")
    sock = socket.socket(af_unix, socket.SOCK_STREAM)
    try:
        sock.settimeout(15.0)
        sock.connect(str(sock_path))
        sock.sendall(broker_req)
        sock.shutdown(socket.SHUT_WR)
        chunks: list[bytes] = []
        while True:
            part = sock.recv(65_536)
            if not part:
                break
            chunks.append(part)
        raw_broker_bytes = b"".join(chunks)
    finally:
        sock.close()

    envelope = json.loads(raw_broker_bytes.decode("utf-8"))
    assert envelope["status"] == "completed"
    assert "qpy_b64" not in envelope["contract"]
    assert "noise_model" not in envelope["contract"]
    assert b"QISKIT" not in raw_broker_bytes
    assert b"default_quantum_errors" not in raw_broker_bytes
    assert b"kraus" not in raw_broker_bytes.lower()
