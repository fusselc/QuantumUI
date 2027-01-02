import sys
import unittest
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend_dir))

from app.services.validation import validate_code


class TestValidation(unittest.TestCase):
    def test_valid_qiskit_circuit(self):
        code = """from qiskit import QuantumCircuit
qc = QuantumCircuit(2, 2)
qc.h(0)
qc.cx(0, 1)
qc.measure([0, 1], [0, 1])
"""
        report = validate_code(code)
        self.assertTrue(report.is_valid)
        self.assertTrue(report.syntax_passed)
        self.assertTrue(report.imports_passed)
        self.assertTrue(report.safety_passed)
        self.assertEqual(len(report.errors), 0)

    def test_empty_code_says_there_is_nothing_to_run(self):
        for code in ("", "  \n"):
            with self.subTest(code=code):
                report = validate_code(code)
                self.assertFalse(report.is_valid)
                self.assertEqual(report.errors, ["There is no code to run. Write a circuit or choose a template."])

    def test_code_without_a_circuit_says_so(self):
        report = validate_code("x = 1")
        self.assertFalse(report.is_valid)
        self.assertEqual(report.errors, ["This code does not create a QuantumCircuit."])

    def test_syntax_error_rejected(self):
        code = """from qiskit import QuantumCircuit
qc = QuantumCircuit(2
qc.h(0)
"""
        report = validate_code(code)
        self.assertFalse(report.is_valid)
        self.assertFalse(report.syntax_passed)
        self.assertTrue(any("Syntax" in e for e in report.errors))

    def test_unauthorized_imports_blocked(self):
        code = """import os
import socket
import cryptography
from qiskit import QuantumCircuit
qc = QuantumCircuit(1, 1)
qc.h(0)
"""
        report = validate_code(code)
        self.assertFalse(report.is_valid)
        self.assertFalse(report.imports_passed)
        self.assertIn("os", report.unauthorized_imports)
        self.assertIn("socket", report.unauthorized_imports)
        self.assertIn("cryptography", report.unauthorized_imports)

    def test_unauthorized_functions_blocked(self):
        code = """from qiskit import QuantumCircuit
qc = QuantumCircuit(1, 1)
eval("qc.h(0)")
"""
        report = validate_code(code)
        self.assertFalse(report.is_valid)
        self.assertTrue(any("eval" in e for e in report.errors))

    def test_crypto_attack_patterns_blocked(self):
        code = """from qiskit import QuantumCircuit
# Run shor's algorithm crack to break RSA key
qc = QuantumCircuit(4)
qc.h(0)
"""
        report = validate_code(code)
        self.assertFalse(report.is_valid)
        self.assertFalse(report.safety_passed)
        self.assertTrue(any("shor" in kw.lower() for kw in report.blocked_keywords))

    def test_qiskit_aer_noise_imports_allowed(self):
        code = """from qiskit import QuantumCircuit
from qiskit_aer.noise import NoiseModel, depolarizing_error, ReadoutError, amplitude_damping_error, phase_damping_error
from qiskit_aer import noise
qc = QuantumCircuit(1, 1)
qc.h(0)
qc.measure(0, 0)
noise_model = NoiseModel()
"""
        report = validate_code(code)
        self.assertTrue(report.is_valid, report.errors)
        self.assertTrue(report.imports_passed)
        self.assertEqual(report.unauthorized_imports, [])

    def test_non_allowlisted_imports_and_crypto_in_noisy_code_blocked(self):
        disallowed_code = """from qiskit import QuantumCircuit
from qiskit_aer import AerSimulator
import qiskit_ibm_runtime
import json
qc = QuantumCircuit(1, 1)
qc.h(0)
"""
        report = validate_code(disallowed_code)
        self.assertFalse(report.is_valid)
        self.assertFalse(report.imports_passed)
        self.assertIn("qiskit_aer", report.unauthorized_imports)
        self.assertIn("qiskit_ibm_runtime", report.unauthorized_imports)
        self.assertIn("json", report.unauthorized_imports)

        crypto_noisy_code = """from qiskit import QuantumCircuit
from qiskit_aer.noise import NoiseModel, depolarizing_error
# Attempt RSA crack with depolarizing error
qc = QuantumCircuit(2, 2)
qc.h(0)
"""
        crypto_report = validate_code(crypto_noisy_code)
        self.assertFalse(crypto_report.is_valid)
        self.assertFalse(crypto_report.safety_passed)


if __name__ == "__main__":
    unittest.main()
