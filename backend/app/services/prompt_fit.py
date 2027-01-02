"""Find the part of a prompt that the matched offline circuit would silently ignore.

These are deliberately narrow text rules. They compare a prompt with the code it matched and only
ever refuse; they never change the circuit.
"""

import re

NUMBER_WORDS = {
    "single": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}
DEFAULT_SHOTS = 1024

EDIT_HINT = "To change a circuit, open a template and edit its code."
SHOTS_HINT = "Open the experiment, then set the number in the Shots box."
HARDWARE_HINT = "Every run stays on the local simulator."

_START = r"(?<![\w'])"  # so "the qubit's gate" is not an S gate
GATES = [  # (name, Qiskit method, pattern)
    ("CNOT", "cx", rf"{_START}(?:cnot|cx|controlled[\s-](?:not|x))\b"),
    ("Toffoli", "ccx", rf"{_START}(?:toffoli|ccx|ccnot)\b"),
    ("CZ", "cz", rf"{_START}(?:cz|controlled[\s-]z)\b"),
    ("SWAP", "swap", rf"{_START}swap\b"),
    ("Hadamard", "h", rf"{_START}(?:hadamards?|h[\s-]gates?)\b"),
    ("X", "x", rf"{_START}(?:pauli[\s-]x\b|(?<!controlled[\s-])(?:x|not)[\s-]gates?\b)"),
    ("Y", "y", rf"{_START}(?:pauli[\s-]y\b|y[\s-]gates?\b)"),
    ("Z", "z", rf"{_START}(?:pauli[\s-]z\b|(?<!controlled[\s-])z[\s-]gates?\b)"),
    ("S", "s", rf"{_START}s[\s-]gates?\b"),
    ("T", "t", rf"{_START}t[\s-]gates?\b"),
    ("P", "p", rf"{_START}(?:p|phase)[\s-]gates?\b"),
    ("RX", "rx", rf"{_START}rx\b"),
    ("RY", "ry", rf"{_START}ry\b"),
    ("RZ", "rz", rf"{_START}rz\b"),
]

_COUNT = rf"(\d[\d,]*k?|{'|'.join(NUMBER_WORDS)})"
SHOTS = [
    rf"\b{_COUNT}\s+(?:shots?|trials?|runs?|repetitions?|samples?)\b",
    rf"\bshots?(?:\s+count)?\s*(?:=|:|to|of)\s*{_COUNT}\b",
    rf"\b(?:measure|flip|toss|run|repeat|sample)\b[^.]*?\b{_COUNT}\s+times\b",
]
HARDWARE = (
    r"\b(?:real|actual|physical)\s+(?:\w+\s+){0,2}"
    r"(?:hardware|devices?|computers?|machines?|processors?|chips?|qpus?)\b"
    r"|\bibm\w*|\bqpus?\b|\bquantum hardware\b"
)
# Only where a clause starts: "gate noise can reduce entanglement" is a question, not an edit.
CHANGE = (
    r"(?:^|[,.;:]\s*|\b(?:and|then|but|also|please)\s+)"
    r"(?:increase|decrease|lower|raise|reduce|replace)\b"
)

PI_ANGLE = r"(-?)(\d*)\s*\*?\s*(?<![a-z])(?:pi|π)(?![a-z])\s*(?:/\s*(\d+))?"
DEGREES = r"(-?\d+(?:\.\d+)?)\s*(?:°|degrees?\b|deg\b)"
CODE_ANGLE = r"math\.pi(?: / (\d+))?"

PROBABILITY = r"(?<![\w.])0?\.50?\s+(?:probability|chance)"
DECIMAL = r"(?<![\w.])\d*\.\d+(?![\w.])(?!\s*(?:°|deg))"
PERCENT = r"(\d+(?:\.\d+)?)\s*(?:%|percent\b)"
CODE_DECIMAL = r"(?<![\w.])\d*\.\d+"


def _count(text: str) -> int:
    if text in NUMBER_WORDS:
        return NUMBER_WORDS[text]
    digits = text.replace(",", "")
    return int(digits[:-1]) * 1000 if digits.endswith("k") else int(digits)


def _requested_angles(prompt_lower: str) -> set[float]:
    """Angles in the prompt, in units of pi."""
    angles = {float(degrees) / 180 for degrees in re.findall(DEGREES, prompt_lower)}
    for sign, multiple, divisor in re.findall(PI_ANGLE, prompt_lower):
        # A zero divisor is not an angle any circuit here has, so it stays unmatched.
        size = float(multiple or 1) / float(divisor or 1) if float(divisor or 1) else float("inf")
        angles.add(-size if sign else size)
    return angles


def unmet_request(prompt_lower: str, code: str) -> tuple[str, str] | None:
    """Return (reason, hint) for the first request that `code` does not meet, or None."""
    if re.search(HARDWARE, prompt_lower):
        return "This offline lab cannot use real quantum hardware", HARDWARE_HINT

    shots = {_count(found) for pattern in SHOTS for found in re.findall(pattern, prompt_lower)}
    if shots - {DEFAULT_SHOTS}:
        return "Your prompt asks for a number of shots, which this offline lab cannot set from a prompt", SHOTS_HINT

    if re.search(CHANGE, prompt_lower):
        return "This offline lab cannot change a circuit from a prompt", EDIT_HINT

    for name, method, pattern in GATES:
        if re.search(pattern, prompt_lower) and f"qc.{method}(" not in code:
            return f"Your prompt mentions the {name} gate, but the closest experiment does not use it", EDIT_HINT

    if _requested_angles(prompt_lower) - {1 / float(divisor or 1) for divisor in re.findall(CODE_ANGLE, code)}:
        return "Your prompt mentions an angle that the closest experiment does not use", EDIT_HINT

    values = {float(value) for value in re.findall(DECIMAL, re.sub(PROBABILITY, " ", prompt_lower))}
    if "noise_model" in code:
        values |= {float(value) / 100 for value in re.findall(PERCENT, prompt_lower)}
    if values - {float(value) for value in re.findall(CODE_DECIMAL, code)}:
        return "Your prompt mentions a value that the closest experiment does not use", EDIT_HINT

    return None
