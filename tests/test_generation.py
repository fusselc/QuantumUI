import sys
import time
import unittest
from pathlib import Path

import pytest

backend_dir = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend_dir))

from app.services.generation import (
    GHZ_CODE,
    OfflineGenerator,
    UnrecognizedPromptError,
    matched_experiment_id,
)
from app.services.policy import SafetyPolicyException
from app.services.templates import TEMPLATES_CATALOG, list_templates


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
        ("Apply the Hadamard gate two times to show interference", "quantum-interference"),
        ("Show how gate noise can reduce entanglement", "noisy-bell-depolarizing"),
        ("coin flip with 0.5 probability", "coin-flipper"),
        ("superposition with 50% probability", "coin-flipper"),
        ("Show how a superposition uses the qubit's gate", "coin-flipper"),
        ("Bell state with 1,024 shots", "quantum-link"),
        ("Bell state using a controlled-NOT gate", "quantum-link"),
        ("phase shift of 45 degrees", "phase-shift"),
        ("phase shift of π/4", "phase-shift"),
        ("readout error of 18%", "readout-error-superposition"),
        ("Flip a coin with probability 0.5", "coin-flipper"),
        ("Flip a coin with a probability of 0.5", "coin-flipper"),
        ("coin flip with 0.5 heads and 0.5 tails", "coin-flipper"),
        ("Flip a coin that lands heads 50% of the time", "coin-flipper"),
        ("noisy coin with 50% probability", "readout-error-superposition"),
        ("Show how gate noise can add errors and reduce entanglement", "noisy-bell-depolarizing"),
        ("Measure the qubit after applying the Hadamard two times to show interference", "quantum-interference"),
        ("Run interference by applying Hadamard two times", "quantum-interference"),
        ("Show interference that gives 0 with 100% probability", "quantum-interference"),
        ("phase shift of pi over 4", "phase-shift"),
        ("phase shift of 0.25 pi", "phase-shift"),
        ("phase shift of pi/4 (0.785 radians)", "phase-shift"),
        ("Use a single run to show superposition", "coin-flipper"),
        ("Entangle two qubits and make two measurements", "quantum-link"),
        ("Bell state with 100% correlation", "quantum-link"),
        ("Simulate gate noise like a real quantum computer", "noisy-bell-depolarizing"),
        ("Show how decoherence affects real quantum computers", "decoherence-damping"),
        ("Show gate noise like IBM quantum hardware", "noisy-bell-depolarizing"),
        ("Show the decoherence found in real quantum computers", "decoherence-damping"),
        ("Why do real devices have readout errors?", "readout-error-superposition"),
    ],
)
def test_supported_requests_still_work(prompt, template_id):
    code = OfflineGenerator().generate_code(prompt).code
    assert code == TEMPLATES_CATALOG[template_id].qiskit_code


@pytest.mark.parametrize(
    "prompt, hint",
    [
        ("Add a Z gate between Hadamards to see constructive interference on state 1", "edit its code"),
        ("Lower the CNOT depolarizing error from 0.08 to 0.01", "edit its code"),
        ("Make the readout error symmetric [[0.90, 0.10], [0.10, 0.90]]", "edit its code"),
        ("Set phase damping to 0.0 to isolate amplitude damping", "edit its code"),
        ("Increase damping rates to watch |1> error counts grow", "edit its code"),
        ("Bell state with an extra X gate on qubit 1", "edit its code"),
        ("put a qubit in superposition then apply a Z gate", "edit its code"),
        ("GHZ state with a swap", "edit its code"),
        ("coin flip using a CNOT", "edit its code"),
        ("make a noisy bell state and lower the error", "edit its code"),
        ("apply a pi/2 phase shift", "edit its code"),
        ("phase shift of pi", "edit its code"),
        ("phase shift of -pi/4", "edit its code"),
        ("phase shift of 3pi/4", "edit its code"),
        ("phase shift of 90 degrees", "edit its code"),
        ("phase shift of pi/0", "edit its code"),
        ("Do 100 coin flips", "Shots box"),
        ("Flip a coin a hundred times", "Shots box"),
        ("Flip a coin a thousand times", "Shots box"),
        ("Flip a coin twelve times", "Shots box"),
        ("Flip a coin twice", "Shots box"),
        ("Flip a coin 1000x", "Shots box"),
        ("bell state with 1 million shots", "Shots box"),
        ("bell state shots 500", "Shots box"),
        ("bell state with 500 measurements", "Shots box"),
        ("coin flip using a Hadamard gate, run the Hadamard 100 times", "Shots box"),
        ("make a biased coin flip with 70% heads", "edit its code"),
        ("coin flip with 70% probability of heads", "edit its code"),
        ("coin flip with probability 0.7", "edit its code"),
        ("noisy Bell with error probability 0.5", "edit its code"),
        ("noisy Bell with a 50% chance of an error", "edit its code"),
        ("phase shift of pi over 2", "edit its code"),
        ("phase shift of 0.5 pi", "edit its code"),
        ("phase shift of 1.57 radians", "edit its code"),
        ("Show how noise works, then lower the gate error", "edit its code"),
        ("Can you make a noisy bell state and lower the error", "edit its code"),
        ("noisy Bell with 0.5 depolarizing error", "edit its code"),
        ("depolarizing bell state with 5% error", "edit its code"),
        ("bell state with 5000 shots", "Shots box"),
        ("bell state with 10k shots", "Shots box"),
        ("bell state with shot count of 2048", "Shots box"),
        ("show me superposition and measure 3 times", "Shots box"),
        ("flip a coin 10 times", "Shots box"),
        ("bell state on real IBM hardware", "local simulator"),
        ("bell state on a real quantum computer", "local simulator"),
        ("run a bell state using IBM", "local simulator"),
        ("submit a bell state to a real device", "local simulator"),
        ("real hardware bell state", "local simulator"),
        ("bell state with a real qpu", "local simulator"),
        ("Can you run a bell state on real hardware", "local simulator"),
        ("Show how gate noise looks, then run it on a real quantum computer", "local simulator"),
        ("run superposition in real hardware", "local simulator"),
        ("execute a coin flip on IBM quantum hardware", "local simulator"),
        ("Use a real quantum computer to flip a coin", "local simulator"),
    ],
)
def test_refuses_what_the_circuit_will_not_do(prompt, hint):
    with pytest.raises(UnrecognizedPromptError) as caught:
        OfflineGenerator().generate_code(prompt)
    assert hint in str(caught.value)
    assert "no circuit was saved" in str(caught.value)


def test_long_odd_prompts_are_refused_quickly():
    started = time.monotonic()
    for prompt in ("bell state" + " " * 3000 + "with 70% heads", f"bell state with {'9' * 5000} shots"):
        with pytest.raises(UnrecognizedPromptError):
            OfflineGenerator().generate_code(prompt)
    assert time.monotonic() - started < 5


def test_gate_refusal_reads_naturally():
    with pytest.raises(
        UnrecognizedPromptError, match="mentions the X gate, but the closest experiment does not use it"
    ):
        OfflineGenerator().generate_code("Bell state with an extra X gate")


CHIPS = {
    "coin-flipper": {
        "Show interference with two Hadamard gates": "quantum-interference",
        "Flip a noisy quantum coin": "readout-error-superposition",
    },
    "quantum-link": {"Entangle three qubits": "ghz-3qubit", "Make a noisy Bell state": "noisy-bell-depolarizing"},
    "phase-shift": {
        "Make a phase flip": "phase-flip",
        "Show interference with two Hadamard gates": "quantum-interference",
    },
    "quantum-interference": {
        "Show decoherence between two Hadamard gates": "decoherence-damping",
        "Flip a quantum coin": "coin-flipper",
    },
    "phase-flip": {"Flip a quantum coin": "coin-flipper", "Apply a phase shift": "phase-shift"},
    "noisy-bell-depolarizing": {
        "Make a Bell state without noise": "quantum-link",
        "Flip a noisy quantum coin": "readout-error-superposition",
    },
    "readout-error-superposition": {
        "Flip a quantum coin without noise": "coin-flipper",
        "Make a noisy Bell state": "noisy-bell-depolarizing",
    },
    "decoherence-damping": {
        "Show interference without noise": "quantum-interference",
        "Make a noisy Bell state": "noisy-bell-depolarizing",
    },
}


def test_every_chip_opens_the_experiment_it_promises():
    assert {t.template_id: t.suggestion_chips for t in list_templates()} == {k: list(v) for k, v in CHIPS.items()}
    for template_id, chips in CHIPS.items():
        for chip, expected in chips.items():
            assert expected != template_id
            assert matched_experiment_id(OfflineGenerator().generate_code(chip).code) == expected, chip


def test_matched_experiment_id_identifies_every_known_circuit():
    for template_id, template in TEMPLATES_CATALOG.items():
        assert matched_experiment_id(template.qiskit_code) == template_id
    assert matched_experiment_id(GHZ_CODE) == "ghz-3qubit"


def test_matched_experiment_id_is_none_for_other_code():
    assert matched_experiment_id("qc = QuantumCircuit(1)") is None


if __name__ == "__main__":
    unittest.main()
