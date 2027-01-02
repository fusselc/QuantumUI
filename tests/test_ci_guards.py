import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from app.main import app
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
client = TestClient(app)


def test_hardware_env_flag_disabled_by_default() -> None:
    assert os.getenv("QUANTUMUI_HARDWARE_ENABLED", "false").lower() == "false"


def test_sandbox_mode_defaults_to_local() -> None:
    assert os.getenv("QUANTUMUI_SANDBOX_MODE", "local").lower() == "local"


def test_docker_socket_never_mounted_in_compose_or_dockerfiles() -> None:
    for rel_path in ("docker-compose.yml", "backend/Dockerfile", "backend/sandbox/Dockerfile"):
        content = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
        assert "docker.sock" not in content, f"{rel_path} must never mount or reference docker.sock"


def test_sandbox_worker_dockerfile_is_minimal_non_root() -> None:
    dockerfile = (REPO_ROOT / "backend" / "sandbox" / "Dockerfile").read_text(encoding="utf-8")
    instructions = "\n".join(
        line for line in dockerfile.splitlines() if line.strip() and not line.strip().startswith("#")
    )
    assert "FROM python:3.11-slim" in instructions
    assert "USER 10001:10001" in instructions
    assert 'ENTRYPOINT ["python", "-I", "/app/sandbox/entrypoint.py"]' in instructions
    for forbidden in (
        "backend/app/main.py",
        "backend/app/api",
        "backend/app/services/store.py",
        "backend/sandbox/broker.py",
        "frontend",
        "data/",
    ):
        assert forbidden not in instructions, f"Worker Dockerfile must not include {forbidden}"


def test_sandbox_worker_image_contains_every_module_it_imports(tmp_path: Path) -> None:
    """The image copies files one by one, so a new import can break it while every other test passes."""
    dockerfile = (REPO_ROOT / "backend" / "sandbox" / "Dockerfile").read_text(encoding="utf-8")
    for source, target in re.findall(r"^COPY (\S+\.py) /app/(\S+)$", dockerfile, flags=re.MULTILINE):
        destination = tmp_path / target
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / source, destination)

    entrypoint = tmp_path / "sandbox" / "entrypoint.py"
    load = f"import runpy; runpy.run_path({str(entrypoint)!r}, run_name='loaded')"
    result = subprocess.run([sys.executable, "-I", "-c", load], capture_output=True, text=True, timeout=60)  # noqa: S603
    assert result.returncode == 0, result.stderr


def test_ci_workflow_enforces_sandbox_integration_and_coverage_floor() -> None:
    ci_yml = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "sandbox-integration:" in ci_yml
    assert "backend/sandbox/Dockerfile" in ci_yml
    assert "pytest -m container_integration" in ci_yml
    assert "--cov-fail-under=83" in ci_yml


def test_ci_runs_keyboard_tests_without_hardware() -> None:
    ci_yml = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "  keyboard-tests:\n" in ci_yml
    job = ci_yml.split("  keyboard-tests:\n", 1)[1].split("\n\n  ", 1)[0]
    assert "npm run e2e" in job
    assert 'QUANTUMUI_HARDWARE_ENABLED: "false"' in job


def test_providers_endpoint_exposes_only_local_simulator() -> None:
    response = client.get("/v1/providers")
    assert response.status_code == 200
    providers = response.json()
    assert isinstance(providers, list)
    assert len(providers) > 0
    for provider in providers:
        assert provider["type"] == "simulator"
        assert provider["id"] == "aer_simulator"
        assert provider["requires_confirmation"] is False


def test_non_simulator_backend_execution_rejected_even_with_token() -> None:
    create_resp = client.post("/v1/experiments", json={"template_id": "coin-flipper"})
    assert create_resp.status_code == 201
    exp_id = create_resp.json()["experiment_id"]

    exec_resp = client.post(
        f"/v1/experiments/{exp_id}/execute",
        json={
            "execution_config": {
                "backend_id": "ibm_brisbane",
                "shots": 256,
            },
            "hardware_confirmation_token": "fake-token-must-still-be-rejected",
        },
    )
    assert exec_resp.status_code == 400
    detail = exec_resp.json()["detail"]
    assert detail["title"] == "Hardware Not Available"

    get_resp = client.get(f"/v1/experiments/{exp_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["execution_result"]["raw_result"] is None


def test_local_development_ports_bind_to_loopback() -> None:
    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    mappings = {line.strip() for line in compose.splitlines() if line.strip().startswith('- "')}
    assert mappings == {'- "127.0.0.1:8000:8000"', '- "127.0.0.1:5173:80"'}
    vite = (REPO_ROOT / "frontend" / "vite.config.ts").read_text(encoding="utf-8")
    assert "host: '127.0.0.1'" in vite
    assert "host: true" not in vite
