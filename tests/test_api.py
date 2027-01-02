import json
import sys
import unittest
from importlib.metadata import version
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

backend_dir = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend_dir))

from app.api.router import store
from app.main import app
from app.models.schemas import ExperimentRecord
from app.services import execution
from app.services.execution import NO_MEASUREMENT, check_circuit
from fastapi.testclient import TestClient

EDITED_CODE = "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nqc.x(0)\nqc.measure(0, 0)\n"

_IMPORT = "from qiskit import QuantumCircuit, QuantumRegister\n"
UNBUILDABLE = {
    "gate on a missing qubit": _IMPORT + "qc = QuantumCircuit(1, 1)\nqc.h(5)\nqc.measure(0, 0)\n",
    "too many qubits from a variable": _IMPORT + "n = 50\nqc = QuantumCircuit(n, n)\nqc.measure(0, 0)\n",
    "too many qubits in two registers": _IMPORT + "qc = QuantumCircuit(QuantumRegister(15), QuantumRegister(15))\n",
    "no circuit": "# QuantumCircuit\nx = 1\n",
}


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
        self.assertNotIn("x-ratelimit-limit", resp.headers)
        self.assertNotIn("x-ratelimit-remaining", resp.headers)
        self.assertNotIn("x-ratelimit-reset", resp.headers)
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
        self.assertEqual(data["schema_version"], "1.1.0")
        self.assertEqual(data["provenance"]["schema_version"], "1.1.0")
        self.assertEqual(data["provenance"]["adapter_used"], "offline_generator")
        self.assertEqual(data["provenance"]["qiskit_version"], version("qiskit"))
        self.assertEqual(data["provenance"]["qiskit_aer_version"], version("qiskit-aer"))
        self.assertTrue(data["sharing_state"]["private"])
        self.assertFalse(data["sharing_state"]["dataset"])
        self.assertFalse(data["provenance"]["hardware_confirmed"])
        self.assertIn("Hadamard", data["circuit_description"])
        self.assertTrue(data["circuit_operations"])

    def test_prompt_experiment_records_which_experiment_matched(self):
        cases = {
            "Create an entangled Bell state": "quantum-link",
            "Generate a 3-qubit GHZ entangled state.": "ghz-3qubit",
            "Entangle three qubits together": "ghz-3qubit",
            "Simulate a noisy Bell state with depolarizing gate error": "noisy-bell-depolarizing",
        }
        for prompt, expected in cases.items():
            with self.subTest(prompt=prompt):
                resp = self.client.post("/v1/experiments", json={"prompt_text": prompt})
                self.assertEqual(resp.status_code, 201)
                self.assertEqual(resp.json()["template_id"], expected)
                saved = self.client.get(f"/v1/experiments/{resp.json()['experiment_id']}")
                self.assertEqual(saved.json()["template_id"], expected)

    def test_regenerate_updates_matched_experiment(self):
        created = self.client.post("/v1/experiments", json={"template_id": "coin-flipper"}).json()
        resp = self.client.post(
            f"/v1/experiments/{created['experiment_id']}/generate",
            json={"prompt_text": "Make a GHZ state"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["template_id"], "ghz-3qubit")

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

        exec_payload = {"execution_config": {"primitive_type": "Sampler", "backend_id": "aer_simulator", "shots": 500}}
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
        edited = "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nqc.x(0)\nqc.measure(0, 0)\n"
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

        exec_payload = {"execution_config": {"backend_id": "ibm_sherbrooke", "shots": 1024}}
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
        self.assertEqual(saved.json()["schema_version"], "1.1.0")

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

    def test_saved_run_records_required_provenance(self):
        created = self.client.post("/v1/experiments", json={"template_id": "coin-flipper"})
        self.assertEqual(created.status_code, 201)
        exp_id = created.json()["experiment_id"]

        executed = self.client.post(
            f"/v1/experiments/{exp_id}/execute",
            json={"execution_config": {"backend_id": "aer_simulator", "shots": 256, "seed_simulator": 7}},
        )
        self.assertEqual(executed.status_code, 200)
        data = executed.json()
        self.assertEqual(data["schema_version"], "1.1.0")
        self.assertTrue(data["prompt_text"])
        self.assertTrue(data["generated_code"])
        self.assertGreaterEqual(len(data["code_version_history"]), 1)
        self.assertEqual(data["code_version_history"][0]["author"], "ai")
        self.assertEqual(data["execution_config"]["backend_id"], "aer_simulator")
        self.assertEqual(data["execution_config"]["shots"], 256)
        self.assertTrue(data["created_at"])
        self.assertTrue(data["updated_at"])
        self.assertTrue(data["sharing_state"]["private"])
        self.assertFalse(data["provenance"]["hardware_confirmed"])
        self.assertEqual(data["provenance"]["qiskit_version"], version("qiskit"))

        run = data["execution_history"][0]
        self.assertEqual(run["prompt_text"], data["prompt_text"])
        self.assertEqual(run["author"], "ai")
        self.assertEqual(run["code_version"], 1)
        self.assertEqual(run["backend_id"], "aer_simulator")
        self.assertEqual(run["shots"], 256)
        self.assertTrue(run["completed_at"])
        self.assertTrue(run["consent_private"])
        self.assertFalse(run["hardware_confirmed"])

        reloaded = self.client.get(f"/v1/experiments/{exp_id}")
        self.assertEqual(reloaded.status_code, 200)
        self.assertEqual(reloaded.json()["execution_history"][0]["shots"], 256)

        listed = self.client.get("/v1/experiments")
        self.assertEqual(listed.status_code, 200)
        self.assertTrue(any(item["experiment_id"] == exp_id for item in listed.json()))

    def test_user_edited_run_keeps_code_provenance(self):
        created = self.client.post("/v1/experiments", json={"template_id": "coin-flipper"})
        exp_id = created.json()["experiment_id"]
        edited = "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nqc.x(0)\nqc.measure(0, 0)\n"
        validated = self.client.post(f"/v1/experiments/{exp_id}/validate", json={"code": edited})
        self.assertEqual(validated.status_code, 200)
        executed = self.client.post(
            f"/v1/experiments/{exp_id}/execute",
            json={"execution_config": {"backend_id": "aer_simulator", "shots": 64}, "code": edited},
        )
        self.assertEqual(executed.status_code, 200)
        data = executed.json()
        self.assertEqual(data["user_edited_code"], edited)
        run = data["execution_history"][-1]
        self.assertEqual(run["author"], "user")
        self.assertGreaterEqual(run["code_version"], 2)
        matching = [entry for entry in data["code_version_history"] if entry["code"] == edited]
        self.assertTrue(matching)
        self.assertEqual(matching[-1]["author"], "user")
        self.assertEqual(run["code_version"], matching[-1]["version"])

    def _coin_flipper(self):
        return self.client.post("/v1/experiments", json={"template_id": "coin-flipper"}).json()

    def _execute(self, exp_id, code):
        return self.client.post(f"/v1/experiments/{exp_id}/execute", json={"code": code}).json()

    def test_run_records_code_version(self):
        created = self._coin_flipper()
        exp_id = created["experiment_id"]
        for code, status, expected in [
            (created["generated_code"], "Complete", 1),
            (EDITED_CODE, "Complete", 2),
            ("import os", "Failed", 3),
        ]:
            with self.subTest(code=code):
                data = self._execute(exp_id, code)
                self.assertEqual(data["execution_result"]["status"], status)
                version_number = data["execution_result"]["backend_metadata"]["code_version"]
                self.assertEqual(version_number, expected)
                self.assertEqual(data["code_version_history"][version_number - 1]["code"], code)

    def test_validating_an_edit_drops_the_old_explanation(self):
        created = self._coin_flipper()
        exp_id = created["experiment_id"]
        self._execute(exp_id, created["generated_code"])
        validated = self.client.post(f"/v1/experiments/{exp_id}/validate", json={"code": EDITED_CODE}).json()
        self.assertTrue(validated["explanation_by_level"]["beginner"].startswith("You edited this circuit"))

        notebook = self.client.get(f"/v1/experiments/{exp_id}/export/notebook").json()
        text = "".join("".join(cell["source"]) for cell in notebook["cells"])
        self.assertIn("qc.x(0)", text)
        self.assertNotIn(created["explanation_by_level"]["beginner"], text)
        self.assertNotIn("|0>:", text)

    def test_revalidating_code_that_ran_keeps_its_counts(self):
        created = self._coin_flipper()
        exp_id = created["experiment_id"]
        for code in (created["generated_code"], EDITED_CODE):
            with self.subTest(code=code):
                ran = self._execute(exp_id, code)
                validated = self.client.post(f"/v1/experiments/{exp_id}/validate", json={"code": code}).json()
                self.assertIn("1024", ran["explanation_by_level"]["beginner"])
                self.assertEqual(validated["explanation_by_level"], ran["explanation_by_level"])

    def _validate(self, code):
        exp_id = self._coin_flipper()["experiment_id"]
        return self.client.post(f"/v1/experiments/{exp_id}/validate", json={"code": code}).json()

    def test_validate_reports_circuits_that_cannot_be_built(self):
        for label, code in UNBUILDABLE.items():
            with self.subTest(label):
                data = self._validate(code)
                report = data["validation_report"]
                self.assertFalse(report["is_valid"])
                self.assertFalse(report["circuit_valid"])
                self.assertTrue(report["safety_passed"])
                self.assertTrue(report["errors"])
                self.assertEqual(data["circuit_operations"], [])
                self.assertNotRegex(" ".join(report["errors"]), r"/home|site-packages|Traceback|\.py\b")

    def test_validate_reports_an_endless_loop(self):
        code = EDITED_CODE + "for i in range(10**12):\n    qc.x(0)\n"
        build = execution.run_circuit_in_sandbox
        with patch.object(
            execution, "run_circuit_in_sandbox", lambda code, timeout_seconds: build(code, timeout_seconds=3)
        ):
            report, view = check_circuit(code)
        self.assertFalse(report.is_valid)
        self.assertIsNone(view)
        self.assertIn("timed out", report.errors[0])

    def test_validate_reports_a_missing_measurement(self):
        for bits in ("1", "1, 1"):
            with self.subTest(bits):
                data = self._validate(f"from qiskit import QuantumCircuit\nqc = QuantumCircuit({bits})\nqc.h(0)\n")
                self.assertFalse(data["validation_report"]["is_valid"])
                self.assertEqual(data["validation_report"]["errors"], [NO_MEASUREMENT])
                self.assertEqual([op["name"] for op in data["circuit_operations"]], ["h"])

    def test_validate_accepts_a_working_edit(self):
        data = self._validate(EDITED_CODE)
        self.assertTrue(data["validation_report"]["is_valid"])
        self.assertEqual(data["validation_report"]["errors"], [])
        self.assertIn("Pauli-X", data["circuit_description"])

    def test_failed_run_is_not_marked_valid(self):
        data = self._execute(self._coin_flipper()["experiment_id"], UNBUILDABLE["gate on a missing qubit"])
        self.assertEqual(data["execution_result"]["status"], "Failed")
        self.assertFalse(data["validation_report"]["is_valid"])
        self.assertEqual(data["validation_report"]["errors"], [data["execution_result"]["error_message"]])

    def test_circuit_that_fails_in_simulation_is_not_called_unbuilt(self):
        code = (
            "from qiskit import QuantumCircuit\nfrom qiskit.circuit import Parameter\n"
            "qc = QuantumCircuit(1, 1)\nqc.rx(Parameter('a'), 0)\nqc.measure(0, 0)\n"
        )
        exp_id = self._coin_flipper()["experiment_id"]
        data = self._execute(exp_id, code)
        self.assertEqual(data["execution_result"]["status"], "Failed")
        self.assertNotIn("did not build", data["circuit_description"])
        self.assertIn(data["execution_result"]["error_message"], data["circuit_description"])

    def test_failed_edit_drops_the_old_explanation(self):
        created = self._coin_flipper()
        failed = self._execute(created["experiment_id"], "import os")
        self.assertTrue(failed["explanation_by_level"]["beginner"].startswith("You edited this circuit"))

    def test_running_emptied_code_fails_and_stays_empty(self):
        created = self._coin_flipper()
        exp_id = created["experiment_id"]
        data = self._execute(exp_id, "")
        self.assertEqual(data["execution_result"]["status"], "Failed")
        self.assertIn("There is no code to run", data["execution_result"]["error_message"])
        self.assertEqual(data["circuit_source_code"], "")

        rerun = self.client.post(f"/v1/experiments/{exp_id}/execute").json()
        self.assertEqual(rerun["execution_result"]["status"], "Failed")
        notebook = self.client.get(f"/v1/experiments/{exp_id}/export/notebook").json()
        self.assertNotIn("qc.h(0)", "".join("".join(cell["source"]) for cell in notebook["cells"]))

    def test_running_the_original_again_clears_the_saved_edit(self):
        created = self._coin_flipper()
        exp_id = created["experiment_id"]
        self.client.post(f"/v1/experiments/{exp_id}/validate", json={"code": EDITED_CODE})
        data = self._execute(exp_id, created["generated_code"])
        self.assertIsNone(data["user_edited_code"])
        self.assertEqual(data["circuit_source_code"], created["generated_code"])

    def test_invalid_requests_are_explained_without_internals(self):
        exp_id = self._coin_flipper()["experiment_id"]
        run = f"/v1/experiments/{exp_id}/execute"
        cases = [
            (run, {"json": {"execution_config": {"shots": 200000}}}, "Shots should be less than or equal to 100000."),
            (run, {"json": {"execution_config": {"shots": "secret-text"}}}, "Shots is not valid."),
            ("/v1/experiments", {"json": {"prompt_text": 5}}, "Prompt should be a valid string."),
            (
                "/v1/experiments",
                {"content": "{", "headers": {"Content-Type": "application/json"}},
                "The request body is not valid JSON.",
            ),
            (f"/v1/experiments/{exp_id}/validate", {"json": {}}, "Code is required."),
        ]
        responses = [(self.client.post(url, **body), expected) for url, body, expected in cases]
        responses.append((self.client.get("/v1/experiments/zzz"), "Experiment id is not valid."))
        for response, expected in responses:
            with self.subTest(expected=expected):
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json()["detail"], expected)

    def test_long_input_is_refused_in_plain_english(self):
        exp_id = self._coin_flipper()["experiment_id"]
        prompt, code = "flip a coin ".ljust(2_001, "z"), (EDITED_CODE + "#").ljust(20_001, "z")
        for path, body, message in [
            ("", {"prompt_text": prompt}, "Prompt must be 2,000 characters or fewer."),
            (f"/{exp_id}/generate", {"prompt_text": prompt}, "Prompt must be 2,000 characters or fewer."),
            (f"/{exp_id}/validate", {"code": code}, "Code must be 20,000 characters or fewer."),
            (f"/{exp_id}/execute", {"code": code}, "Code must be 20,000 characters or fewer."),
        ]:
            with self.subTest(path or "create"):
                resp = self.client.post(f"/v1/experiments{path}", json=body)
                self.assertEqual(resp.status_code, 422)
                self.assertEqual(resp.json()["detail"], message)
                self.assertNotIn("zzz", resp.text)

    def test_input_at_the_limit_is_accepted(self):
        data = self._validate((EDITED_CODE + "#").ljust(20_000, "z"))
        self.assertTrue(data["validation_report"]["is_valid"])

    def test_saved_experiment_with_long_text_still_opens(self):
        record = ExperimentRecord(prompt_text="p" * 3_000, generated_code=EDITED_CODE + "#" * 21_000)
        store.save(record)
        resp = self.client.get(f"/v1/experiments/{record.experiment_id}")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json()["prompt_text"]), 3_000)

    def test_two_run_history_keeps_per_run_snapshots(self):
        created = self.client.post("/v1/experiments", json={"template_id": "coin-flipper"})
        exp_id = created.json()["experiment_id"]
        first = self.client.post(
            f"/v1/experiments/{exp_id}/execute",
            json={"execution_config": {"backend_id": "aer_simulator", "shots": 32}},
        )
        second = self.client.post(
            f"/v1/experiments/{exp_id}/execute",
            json={"execution_config": {"backend_id": "aer_simulator", "shots": 48}},
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        history = second.json()["execution_history"]
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["shots"], 32)
        self.assertEqual(history[1]["shots"], 48)
        for run in history:
            self.assertEqual(run["backend_id"], "aer_simulator")
            self.assertTrue(run["completed_at"])
            self.assertTrue(run["consent_private"])
            self.assertEqual(run["prompt_text"], second.json()["prompt_text"])

    def test_get_unreadable_experiment_returns_problem_details(self):
        experiment_id = uuid4()
        path = store._file_path(experiment_id)
        path.write_text("{ not json", encoding="utf-8")
        try:
            resp = self.client.get(f"/v1/experiments/{experiment_id}")
            self.assertEqual(resp.status_code, 422)
            detail = resp.json()["detail"]
            self.assertEqual(detail["title"], "Experiment Record Unreadable")
            self.assertIn(str(experiment_id), detail["detail"])
            self.assertNotIn("Traceback", detail["detail"])
        finally:
            if path.exists():
                path.unlink()
            store._memory_cache.pop(str(experiment_id), None)

    def test_get_future_schema_returns_conflict(self):
        experiment_id = uuid4()
        path = store._file_path(experiment_id)
        payload = {
            "schema_version": "2.0.0",
            "experiment_id": str(experiment_id),
            "prompt_text": "Future record",
            "generated_code": "qc = QuantumCircuit(1)",
        }
        path.write_text(json.dumps(payload), encoding="utf-8")
        try:
            resp = self.client.get(f"/v1/experiments/{experiment_id}")
            self.assertEqual(resp.status_code, 409)
            detail = resp.json()["detail"]
            self.assertEqual(detail["title"], "Unsupported Experiment Schema")
            self.assertIn("left unchanged", detail["detail"].lower())
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["schema_version"], "2.0.0")
        finally:
            if path.exists():
                path.unlink()
            store._memory_cache.pop(str(experiment_id), None)

    def test_legacy_file_round_trip_through_api(self):
        experiment_id = UUID("11111111-1111-4111-8111-111111111111")
        fixture = Path(__file__).resolve().parent / "fixtures" / "experiment_records" / "unversioned_v010.json"
        path = store._file_path(experiment_id)
        path.write_text(fixture.read_text(encoding="utf-8"), encoding="utf-8")
        store._memory_cache.pop(str(experiment_id), None)
        try:
            resp = self.client.get(f"/v1/experiments/{experiment_id}")
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data["schema_version"], "1.1.0")
            self.assertEqual(data["prompt_text"], "Show superposition happen")
            self.assertTrue(data["sharing_state"]["private"])
            rewritten = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(rewritten["schema_version"], "1.1.0")
        finally:
            if path.exists():
                path.unlink()
            store._memory_cache.pop(str(experiment_id), None)


if __name__ == "__main__":
    unittest.main()
