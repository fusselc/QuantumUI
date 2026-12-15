import sys
import unittest
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend_dir))

from app.models.schemas import ExecutionConfig, ExecutionStatus
from app.services.execution import ExecutionService


class TestExecution(unittest.TestCase):
    def test_simulate_hadamard(self):
        code = """from qiskit import QuantumCircuit
qc = QuantumCircuit(1, 1)
qc.h(0)
qc.measure(0, 0)
"""
        config = ExecutionConfig(shots=1000)
        result = ExecutionService.execute(code, config)
        self.assertEqual(result.status, ExecutionStatus.COMPLETE)
        self.assertIsNotNone(result.raw_result)
        self.assertIn("0", result.raw_result)
        self.assertIn("1", result.raw_result)
        self.assertTrue(350 <= result.raw_result["0"] <= 650)
        self.assertTrue(350 <= result.raw_result["1"] <= 650)
        self.assertEqual(result.backend_metadata["simulator"], "aer_simulator")
        self.assertEqual(result.backend_metadata["shots"], 1000)
        self.assertIn("qiskit_version", result.backend_metadata)
        self.assertNotEqual(result.backend_metadata["qiskit_version"], "unknown")

    def test_simulate_bell_state(self):
        code = """from qiskit import QuantumCircuit
qc = QuantumCircuit(2, 2)
qc.h(0)
qc.cx(0, 1)
qc.measure([0, 1], [0, 1])
"""
        config = ExecutionConfig(shots=1000)
        result = ExecutionService.execute(code, config)
        self.assertEqual(result.status, ExecutionStatus.COMPLETE)
        self.assertIn("00", result.raw_result)
        self.assertIn("11", result.raw_result)
        self.assertEqual(result.raw_result.get("01", 0), 0)
        self.assertEqual(result.raw_result.get("10", 0), 0)
        self.assertEqual(sum(result.raw_result.values()), 1000)
        self.assertEqual(result.backend_metadata["simulator"], "aer_simulator")

    def test_hardware_execution_safety_gate(self):
        code = """from qiskit import QuantumCircuit
qc = QuantumCircuit(1, 1)
qc.h(0)
qc.measure(0, 0)
"""
        config = ExecutionConfig(backend_id="ibm_sherbrooke", shots=1000)
        result = ExecutionService.execute(code, config)
        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertIn("not available", result.error_message.lower())
        self.assertIsNone(result.raw_result)

    def test_ideal_run_reports_noise_disabled(self):
        code = """from qiskit import QuantumCircuit
qc = QuantumCircuit(1, 1)
qc.h(0)
qc.measure(0, 0)
"""
        result = ExecutionService.execute(code, ExecutionConfig(shots=512, seed_simulator=7))
        self.assertEqual(result.status, ExecutionStatus.COMPLETE)
        self.assertFalse(result.noise_metadata.enabled)
        self.assertFalse(result.backend_metadata["noise_enabled"])
        self.assertEqual(result.backend_metadata["simulation_mode"], "ideal")

    def test_simulate_noisy_bell_seeded_deterministic(self):
        code = """from qiskit import QuantumCircuit
from qiskit_aer.noise import NoiseModel, depolarizing_error

qc = QuantumCircuit(2, 2)
qc.h(0)
qc.cx(0, 1)
qc.measure([0, 1], [0, 1])

noise_model = NoiseModel()
noise_model.add_all_qubit_quantum_error(depolarizing_error(0.02, 1), ['h'])
noise_model.add_all_qubit_quantum_error(depolarizing_error(0.08, 2), ['cx'])
"""
        config = ExecutionConfig(shots=1000, seed_simulator=42)
        first = ExecutionService.execute(code, config)
        second = ExecutionService.execute(code, config)

        self.assertEqual(first.status, ExecutionStatus.COMPLETE)
        self.assertEqual(first.raw_result, second.raw_result)
        self.assertEqual(sum(first.raw_result.values()), 1000)
        self.assertGreater(first.raw_result.get("01", 0) + first.raw_result.get("10", 0), 0)
        self.assertTrue(first.noise_metadata.enabled)
        self.assertIn("cx", first.noise_metadata.noise_instructions)
        self.assertIn("h", first.noise_metadata.noise_instructions)
        self.assertTrue(first.backend_metadata["noise_enabled"])
        self.assertEqual(first.backend_metadata["simulation_mode"], "noisy")
        self.assertEqual(first.backend_metadata["seed_simulator"], 42)
        self.assertGreaterEqual(first.backend_metadata["circuit_depth"], 1)
        self.assertGreaterEqual(first.backend_metadata["transpiled_depth"], 1)

    def test_invalid_noise_model_variable_fails_safely(self):
        code = """from qiskit import QuantumCircuit
qc = QuantumCircuit(1, 1)
qc.h(0)
qc.measure(0, 0)
noise_model = "not a NoiseModel"
"""
        result = ExecutionService.execute(code, ExecutionConfig(shots=100))
        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertIn("NoiseModel", result.error_message)
        self.assertIsNone(result.raw_result)


if __name__ == "__main__":
    unittest.main()
