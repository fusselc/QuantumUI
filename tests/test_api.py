import sys
import unittest
from importlib.metadata import version
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend_dir))

from app.main import app
from fastapi.testclient import TestClient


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
        self.assertGreaterEqual(len(templates), 8)
        template_ids = {t["template_id"] for t in templates}
        self.assertIn("coin-flipper", template_ids)
        self.assertIn("quantum-link", template_ids)
        self.assertIn("noisy-bell-depolarizing", template_ids)
        self.assertIn("readout-error-superposition", template_ids)
        self.assertIn("decoherence-damping", template_ids)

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
        self.assertFalse(data["execution_result"]["noise_metadata"]["enabled"])
        self.assertIsNotNone(data["explanation_by_level"]["beginner"])
        self.assertIn("local Qiskit Aer", data["explanation_by_level"]["beginner"])

    def test_create_and_execute_noisy_template_end_to_end(self):
        resp = self.client.post(
            "/v1/experiments",
            json={"prompt_text": "Run a noisy Bell state with depolarizing gate error"},
        )
        self.assertEqual(resp.status_code, 201)
        created = resp.json()
        self.assertTrue(created["validation_report"]["is_valid"])
        self.assertIn("NoiseModel", created["generated_code"])

        exp_id = created["experiment_id"]
        exec_resp = self.client.post(
            f"/v1/experiments/{exp_id}/execute",
            json={
                "execution_config": {
                    "backend_id": "aer_simulator",
                    "shots": 1000,
                    "seed_simulator": 42,
                }
            },
        )
        self.assertEqual(exec_resp.status_code, 200)
        data = exec_resp.json()
        exec_result = data["execution_result"]
        self.assertEqual(exec_result["status"], "Complete")
        self.assertTrue(exec_result["noise_metadata"]["enabled"])
        self.assertTrue(exec_result["backend_metadata"]["noise_enabled"])
        self.assertEqual(exec_result["backend_metadata"]["simulation_mode"], "noisy")
        self.assertGreater(
            exec_result["raw_result"].get("01", 0) + exec_result["raw_result"].get("10", 0),
            0,
        )
        self.assertIn("local Qiskit Aer", data["explanation_by_level"]["beginner"])
        self.assertIn("NoiseModel", data["explanation_by_level"]["beginner"])
        self.assertIn("NoiseModel", data["explanation_by_level"]["intermediate"])
        self.assertIn("Kraus", data["explanation_by_level"]["technical"])

    def test_execution_history_tracks_runs_for_comparison(self):
        resp = self.client.post("/v1/experiments", json={"template_id": "noisy-bell-depolarizing"})
        self.assertEqual(resp.status_code, 201)
        exp_id = resp.json()["experiment_id"]

        run1 = self.client.post(
            f"/v1/experiments/{exp_id}/execute",
            json={
                "execution_config": {
                    "backend_id": "aer_simulator",
                    "shots": 500,
                    "seed_simulator": 42,
                }
            },
        )
        self.assertEqual(run1.status_code, 200)
        self.assertEqual(len(run1.json()["execution_history"]), 1)

        ideal_bell = (
            "from qiskit import QuantumCircuit\n"
            "qc = QuantumCircuit(2, 2)\n"
            "qc.h(0)\n"
            "qc.cx(0, 1)\n"
            "qc.measure([0, 1], [0, 1])\n"
        )
        run2 = self.client.post(
            f"/v1/experiments/{exp_id}/execute",
            json={
                "execution_config": {
                    "backend_id": "aer_simulator",
                    "shots": 500,
                    "seed_simulator": 42,
                },
                "code": ideal_bell,
            },
        )
        self.assertEqual(run2.status_code, 200)
        history = run2.json()["execution_history"]
        self.assertEqual(len(history), 2)

        self.assertEqual(history[0]["run_number"], 1)
        self.assertEqual(history[0]["author"], "ai")
        self.assertTrue(history[0]["noise_metadata"]["enabled"])
        self.assertGreater(history[0]["raw_result"].get("01", 0) + history[0]["raw_result"].get("10", 0), 0)
        self.assertGreaterEqual(history[0]["backend_metadata"]["transpiled_depth"], 1)

        self.assertEqual(history[1]["run_number"], 2)
        self.assertEqual(history[1]["author"], "user")
        self.assertFalse(history[1]["noise_metadata"]["enabled"])
        self.assertEqual(history[1]["raw_result"].get("01", 0), 0)
        self.assertEqual(history[1]["raw_result"].get("10", 0), 0)
        self.assertGreaterEqual(history[1]["backend_metadata"]["transpiled_depth"], 1)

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
