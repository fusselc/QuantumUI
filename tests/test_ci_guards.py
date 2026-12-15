import os

from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)


def test_hardware_env_flag_disabled_by_default() -> None:
    assert os.getenv("QUANTUMUI_HARDWARE_ENABLED", "false").lower() == "false"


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
