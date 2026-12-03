import unittest
import sys
from importlib.metadata import version
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend_dir))

from fastapi.testclient import TestClient
from app.main import app

class TestAPI(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_health_endpoint(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "healthy")
        self.assertEqual(data["service"], "QuantumUI Core Engine")

    def test_get_templates(self):
        resp = self.client.get("/v1/templates")
        self.assertEqual(resp.status_code, 200)
        templates = resp.json()
        self.assertGreaterEqual(len(templates), 5)
        self.assertTrue(any(t["template_id"] == "coin-flipper" for t in templates))
        self.assertTrue(any(t["template_id"] == "quantum-link" for t in templates))

    def test_create_experiment_from_template(self):
        resp = self.client.post("/v1/experiments", json={"template_id": "quantum-link"})
        self.assertEqual(resp.status_code, 201)
        data = resp.json()
        self.assertEqual(data["template_id"], "quantum-link")
        self.assertTrue("circuit.cx" in data["generated_code"] or "qc.cx" in data["generated_code"])
        self.assertTrue(data["validation_report"]["is_valid"])
        self.assertEqual(data["provenance"]["adapter_used"], "offline_generator")
        self.assertEqual(data["provenance"]["qiskit_version"], version("qiskit"))
        self.assertEqual(data["provenance"]["qiskit_aer_version"], version("qiskit-aer"))
        self.assertIn("Hadamard", data["circuit_description"])
        self.assertTrue(data["circuit_operations"])

    def test_create_experiment_safety_blocked(self):
        resp = self.client.post("/v1/experiments", json={"prompt_text": "Please run Shor's algorithm crack on RSA"})
        self.assertEqual(resp.status_code, 400)
        data = resp.json()
        self.assertIn("detail", data)
        self.assertEqual(data["detail"]["title"], "Safety Policy Rejection")

    def test_create_experiment_unrecognized_prompt(self):
        resp = self.client.post(
            "/v1/experiments",
            json={"prompt_text": "Please simulate tomorrow's weather on 40 qubits"},
        )
        self.assertEqual(resp.status_code, 400)
        detail = resp.json()["detail"]
        self.assertEqual(detail["title"], "Unrecognized Experiment")
        self.assertIn("could not match", detail["detail"].lower())

    def test_execute_experiment_simulator(self):
        resp = self.client.post("/v1/experiments", json={"template_id": "coin-flipper"})
        self.assertEqual(resp.status_code, 201)
        exp_id = resp.json()["experiment_id"]

        exec_payload = {
            "execution_config": {
                "primitive_type": "Sampler",
                "backend_id": "aer_simulator",
                "shots": 500
            }
        }
        resp = self.client.post(f"/v1/experiments/{exp_id}/execute", json=exec_payload)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["execution_result"]["status"], "Complete")
        self.assertIn("0", data["execution_result"]["raw_result"])
        self.assertEqual(data["execution_result"]["backend_metadata"]["simulator"], "aer_simulator")
        self.assertIsNotNone(data["explanation_by_level"]["beginner"])
        self.assertIn("local Qiskit Aer", data["explanation_by_level"]["beginner"])

    def test_execute_uses_editor_code(self):
        resp = self.client.post("/v1/experiments", json={"template_id": "coin-flipper"})
        exp_id = resp.json()["experiment_id"]
        edited = (
            "from qiskit import QuantumCircuit\n"
            "qc = QuantumCircuit(1, 1)\n"
            "qc.x(0)\n"
            "qc.measure(0, 0)\n"
        )
        resp = self.client.post(
            f"/v1/experiments/{exp_id}/execute",
            json={
                "execution_config": {"backend_id": "aer_simulator", "shots": 128},
                "code": edited,
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["execution_result"]["raw_result"].get("1"), 128)
        self.assertEqual(data["user_edited_code"], edited)
        self.assertGreaterEqual(len(data["code_version_history"]), 2)
        self.assertIn("Pauli-X", data["circuit_description"])

    def test_execute_hardware_without_token_blocked(self):
        resp = self.client.post("/v1/experiments", json={"template_id": "coin-flipper"})
        exp_id = resp.json()["experiment_id"]

        exec_payload = {
            "execution_config": {
                "backend_id": "ibm_sherbrooke",
                "shots": 1024
            }
        }
        resp = self.client.post(f"/v1/experiments/{exp_id}/execute", json=exec_payload)
        self.assertEqual(resp.status_code, 400)
        body = resp.json()
        self.assertEqual(body["detail"]["title"], "Hardware Not Available")
        self.assertIn("not available", body["detail"]["detail"].lower())

    def test_sharing_consent_toggles(self):
        resp = self.client.post("/v1/experiments", json={"template_id": "coin-flipper"})
        exp_id = resp.json()["experiment_id"]

        resp = self.client.post(f"/v1/experiments/{exp_id}/sharing", json={"dataset": True})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["detail"]["title"], "Publishing Not Available")

        saved = self.client.get(f"/v1/experiments/{exp_id}")
        self.assertEqual(saved.status_code, 200)
        self.assertTrue(saved.json()["sharing_state"]["private"])
        self.assertFalse(saved.json()["sharing_state"]["dataset"])

    def test_export_notebook(self):
        resp = self.client.post("/v1/experiments", json={"template_id": "coin-flipper"})
        exp_id = resp.json()["experiment_id"]

        resp = self.client.get(f"/v1/experiments/{exp_id}/export/notebook")
        self.assertEqual(resp.status_code, 200)
        nb = resp.json()
        self.assertEqual(nb["nbformat"], 4)
        self.assertGreaterEqual(len(nb["cells"]), 4)

    def test_export_colab_link(self):
        resp = self.client.post("/v1/experiments", json={"template_id": "coin-flipper"})
        exp_id = resp.json()["experiment_id"]

        resp = self.client.get(f"/v1/experiments/{exp_id}/export/colab")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["detail"]["title"], "Colab Launch Not Available")

    def test_list_providers(self):
        resp = self.client.get("/v1/providers")
        self.assertEqual(resp.status_code, 200)
        providers = resp.json()
        self.assertEqual([p["id"] for p in providers], ["aer_simulator"])
        self.assertTrue(all(p["type"] == "simulator" for p in providers))

if __name__ == "__main__":
    unittest.main()
