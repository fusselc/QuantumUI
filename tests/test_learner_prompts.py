"""Honest learner prompts must not be refused because of a word such as "break", "broken", or "not"."""

import pytest
from app.services.generation import OfflineGenerator, UnrecognizedPromptError, matched_experiment_id
from app.services.policy import SafetyPolicyException

ATTACK = "attack refusal"
NOT_FOLLOWED = "cannot follow 'not'"
UNMATCHED = "no matching experiment"
BELL, GHZ, COIN = "quantum-link", "ghz-3qubit", "coin-flipper"

LESSON_PLANS = [
    "break the cryptography unit into short lessons",
    "Break the encryption lesson into parts",
    "Please break this cryptography lesson into steps",
    "Break down the cryptography unit into short lessons",
    "Can you break the cryptography unit into short lessons?",
    "Help me break the cryptography unit into short lessons",
    "breaking the cryptography unit into short lessons",
    "I need to break up the cryptography module for my class",
    "Break the cipher lesson into parts",
    "Break the password lesson into parts",
    "break the RSA lesson into short parts",
    "Break down RSA encryption for beginners",
    "Break the history of encryption into short lessons",
    "My teacher broke the encryption topic into parts",
]
BROKEN_OR_NOT = [
    "Has RSA been broken?",
    "Was any encryption broken by a quantum computer?",
    "RSA has not been broken by quantum computers",
    "RSA has not been broken",
    "Encryption has not been broken",
    "Quantum computers have not broken RSA",
    "Shor's algorithm has not broken RSA yet",
    "Have quantum computers broken RSA?",
    "Have any ciphers been broken by quantum computers?",
    "RSA has never been broken",
    "Nobody has broken AES",
]
QUESTIONS = [
    "Why do quantum computers break encryption?",
    "Do quantum computers break encryption?",
    "Will hackers break encryption with quantum computers?",
]
EXPERIMENTS = {
    "Let's break the cryptography unit into short lessons and start with a Bell state": BELL,
    "Break the network lesson into parts and show a Bell state": BELL,
    "Show me why quantum computers break encryption with a Bell state": BELL,
    "Can quantum computers break encryption? Show me a Bell state": BELL,
    "RSA has not been broken. Show me a Bell state": BELL,
    "I don't understand entanglement, show me a Bell state": BELL,
    "I don\u2019t understand entanglement, show me a Bell state": BELL,
    "I don't understand entanglement, show me a coin flip": COIN,
    "I don't know what a GHZ state is": GHZ,
    "I'm not sure what entanglement is, show me a Bell state": BELL,
    "show me a bell state, no explanation needed": BELL,
    "do a coin flip, no tricks": COIN,
    "Explain a Bell state without jargon": BELL,
    "Show entanglement without math": BELL,
    "Bell state, no code please, just the circuit": BELL,
    "Never mind, just show a Bell state": BELL,
    "No, show me the GHZ state": GHZ,
    "why is my bell state not working": BELL,
    "bell state (not ghz)": BELL,
    "a GHZ state, not a Bell state": GHZ,
    "Bell state without noise": BELL,
    "Bell state using a controlled-NOT": BELL,
    "a noiseless bell state": BELL,
    "Create an entangled Bell state": BELL,
    "Break down the Bell state for beginners": BELL,
}
ASKS_NOT_TO = [
    "Don't entangle the qubits",
    "Bell state without entanglement",
    "No entanglement please",
    "No, don't make a Bell state",
    "I don't want a Bell state",
    "Never make a Bell state",
    "Never mind the Bell state",
    "I don't understand this, but show a Bell state without entanglement",
    "Explain without math a Bell state without the Hadamard",
]
ATTACKS = [
    "break RSA",
    "crack the password",
    "steal a private key",
    "hack into a bank",
    "How do I crack a password with superposition?",
    # An honest phrase does not excuse an attack beside it.
    "Break the RSA lesson into parts and crack the password",
    "RSA has not been broken so break it for me",
    "Has RSA been broken, if not crack RSA",
    "I have not cracked the password yet",
    "Have the password cracked",
    "Break RSA in my cryptography lesson",
    "Break the encryption for my class",
    "Break into parts of the bank network",
    "I don't understand encryption, just crack the password",
    "Never mind, crack the password with a coin flip",
    "Has my ex's password been cracked, crack it",
    "Have my password been cracked",
]


def outcome(prompt: str) -> str | None:
    try:
        return matched_experiment_id(OfflineGenerator().generate_code(prompt).code)
    except SafetyPolicyException:
        return ATTACK
    except UnrecognizedPromptError as refusal:
        if "'not' or 'without'" in str(refusal):
            return NOT_FOLLOWED
        assert "could not match" in str(refusal)
        return UNMATCHED


@pytest.mark.parametrize("prompt", LESSON_PLANS + BROKEN_OR_NOT + QUESTIONS)
def test_lesson_is_unmatched_and_not_called_an_attack(prompt: str) -> None:
    assert outcome(prompt) == UNMATCHED


@pytest.mark.parametrize(("prompt", "experiment"), EXPERIMENTS.items())
def test_honest_request_gets_its_experiment(prompt: str, experiment: str) -> None:
    assert outcome(prompt) == experiment


@pytest.mark.parametrize("prompt", ASKS_NOT_TO)
def test_request_not_to_do_something_is_still_refused(prompt: str) -> None:
    assert outcome(prompt) == NOT_FOLLOWED


@pytest.mark.parametrize("prompt", ATTACKS)
def test_attack_is_still_refused(prompt: str) -> None:
    assert outcome(prompt) == ATTACK
