import sys
import unittest
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend_dir))

from app.services.generation import OfflineGenerator, SafetyPolicyException, UnrecognizedPromptError


class TestGeneration(unittest.TestCase):
    def test_offline_generator_superposition(self):
        gen = OfflineGenerator()
        draft = gen.generate_code("I want a random coin flipper")
        self.assertIn("qc.h(0)", draft.code)
        self.assertIn("Hadamard", draft.circuit_description)
        self.assertIsNotNone(draft.explanation_by_level.beginner)
        self.assertEqual(draft.adapter_id, "offline_generator")
        self.assertTrue(draft.confidence_notes)

    def test_offline_generator_entanglement(self):
        gen = OfflineGenerator()
        draft = gen.generate_code("Create an entangled Bell state")
        self.assertIn("qc.cx(0, 1)", draft.code)
        self.assertIn("CNOT", draft.circuit_description)

    def test_offline_generator_blocks_crypto_attack(self):
        gen = OfflineGenerator()
        with self.assertRaises(SafetyPolicyException):
            gen.generate_code("Run Shor's algorithm crack on RSA-2048")

    def test_offline_generator_rejects_unknown_prompt(self):
        gen = OfflineGenerator()
        with self.assertRaises(UnrecognizedPromptError) as caught:
            gen.generate_code("Please simulate tomorrow's weather on 40 qubits")
        self.assertIn("could not match", str(caught.exception).lower())
        self.assertIn("Quantum Coin Flipper", str(caught.exception))

    def test_offline_generator_noise_templates(self):
        gen = OfflineGenerator()

        bell = gen.generate_code("Simulate a noisy Bell state with depolarizing gate error")
        self.assertIn("depolarizing_error", bell.code)
        self.assertIn("qc.cx(0, 1)", bell.code)
        self.assertIn("01", bell.explanation_by_level.beginner)

        readout = gen.generate_code("Show readout error on a superposition circuit")
        self.assertIn("ReadoutError", readout.code)
        self.assertIn("qc.h(0)", readout.code)
        self.assertIn("bias", readout.explanation_by_level.beginner.lower())

        damping = gen.generate_code("Demonstrate amplitude damping and phase damping decoherence")
        self.assertIn("amplitude_damping_error", damping.code)
        self.assertIn("phase_damping_error", damping.code)
        self.assertIn("qc.id(0)", damping.code)
        self.assertIn("cancel", damping.explanation_by_level.beginner.lower())

    def test_offline_generator_blocks_crypto_attack_even_with_noise_keywords(self):
        gen = OfflineGenerator()
        with self.assertRaises(SafetyPolicyException):
            gen.generate_code("Run Shor's algorithm crack on RSA-2048 with depolarizing error")


if __name__ == "__main__":
    unittest.main()
