import sys
import unittest
from pathlib import Path

import pytest

backend_dir = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend_dir))

from app.services.generation import (
    GHZ_CODE,
    OfflineGenerator,
    SafetyPolicyException,
    UnrecognizedPromptError,
    matched_experiment_id,
)
from app.services.templates import TEMPLATES_CATALOG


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


@pytest.mark.parametrize(
    "prompt",
    [
        "GHZ state with 4 qubits",
        "Make a 5-qubit GHZ state",
        "Entangle four qubits",
        "Create a Bell state on three qubits",
        "Grover search on 3 qubits",
        "Build a GHZ-4 state",
    ],
)
def test_refuses_qubit_count_it_cannot_build(prompt):
    with pytest.raises(UnrecognizedPromptError):
        OfflineGenerator().generate_code(prompt)


@pytest.mark.parametrize(
    "prompt",
    [
        "Don't entangle anything, just flip one qubit",
        "Don\u2019t entangle the qubits",
        "Superposition without a Hadamard gate",
        "Two qubits that are not entangled",
        "Bell state without gate noise",
    ],
)
def test_refuses_negated_instructions(prompt):
    with pytest.raises(UnrecognizedPromptError):
        OfflineGenerator().generate_code(prompt)


@pytest.mark.parametrize(
    "prompt",
    [
        "Show me how noise affects entanglement",
        "A quantum coin with noise",
        "Noisy GHZ state",
    ],
)
def test_refuses_to_drop_a_noise_request(prompt):
    with pytest.raises(UnrecognizedPromptError):
        OfflineGenerator().generate_code(prompt)


def test_phrase_is_not_matched_inside_another_word():
    # "swap gate" contains the letters "p gate".
    with pytest.raises(UnrecognizedPromptError):
        OfflineGenerator().generate_code("Show me a swap gate")


@pytest.mark.parametrize("prompt", ["flip a quantum coin", "Flip a coin", "Do a quantum coin toss"])
def test_natural_coin_flip_phrasing(prompt):
    code = OfflineGenerator().generate_code(prompt).code
    assert code == TEMPLATES_CATALOG["coin-flipper"].qiskit_code


@pytest.mark.parametrize(
    "prompt, template_id",
    [
        ("flip a noisy quantum coin", "readout-error-superposition"),
        ("Bell state without noise", "quantum-link"),
        ("Bell state using a controlled-NOT", "quantum-link"),
        ("Bell state with 1-qubit and 2-qubit depolarizing gate errors", "noisy-bell-depolarizing"),
        *[(template.prompt_text, template_id) for template_id, template in TEMPLATES_CATALOG.items()],
    ],
)
def test_supported_requests_still_work(prompt, template_id):
    code = OfflineGenerator().generate_code(prompt).code
    assert code == TEMPLATES_CATALOG[template_id].qiskit_code


def test_matched_experiment_id_identifies_every_known_circuit():
    for template_id, template in TEMPLATES_CATALOG.items():
        assert matched_experiment_id(template.qiskit_code) == template_id
    assert matched_experiment_id(GHZ_CODE) == "ghz-3qubit"


def test_matched_experiment_id_is_none_for_other_code():
    assert matched_experiment_id("qc = QuantumCircuit(1)") is None


if __name__ == "__main__":
    unittest.main()
