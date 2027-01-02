"""Find the part of a prompt that the matched offline circuit would silently ignore.

These are deliberately narrow text rules. They compare a prompt with the code it matched and only
ever refuse; they never change the circuit.
"""

import math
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

# Any count that is not plain digits or a small number word is simply "not the default".
_COUNT = (
    rf"(\d[\d,.]*k?(?: (?:hundred|thousand|million))?|{'|'.join(NUMBER_WORDS)}"
    r"|eleven|twelve|fifteen|twenty|thirty|fifty|(?:a |one )?(?:dozen|hundred|thousand|million))"
)
RUN_COUNTS = [
    rf"\b{_COUNT}[ -](?:runs?|(?:(?:quantum )?coin )?(?:flips?|toss(?:es)?))\b",
]
SHOT_COUNTS = [
    rf"\b{_COUNT}[ -](?:shots?|trials?|repetitions?|samples?)\b",
    rf"\bshots?(?: count)? ?(?:=|:|to|of) ?{_COUNT}\b",
    r"\bshots? (\d[\d,]{2,}k?)\b",
]
MEASUREMENT_COUNT = rf"\b{_COUNT} measurements?\b"
REPEATS = rf"\b(?:measure|flip|toss|run|repeat|sample)\w*\b([^.]*?)\b(?:{_COUNT} times|(\d[\d,]*) ?x|(twice))\b"
HADAMARD_LAST = r"(?:hadamards?|\bh)(?: gates?)? $"
_DEVICE = r"(?:hardware|devices?|computers?|machines?|processors?|chips?|qpus?)"
HARDWARE = (
    rf"\b(?:real|actual|physical) (?:\w+ ){{0,2}}{_DEVICE}\b"
    rf"|\bibm\w*(?:'s)?(?: quantum)?(?: {_DEVICE})?\b|\bqpus?\b|\bquantum hardware\b"
)
# A mention is refused unless it is clearly a question or comparison, and always when it asks to run there.
_ARTICLE = r"(?: (?:an?|the|some|my))? $"
RUNS_ON_HARDWARE = (
    rf"\b(?:on|using|use|via|through){_ARTICLE}"
    rf"|\b(?:submit|send|connect)\w*\b[^.;:]* to{_ARTICLE}"
    rf"|\b(?:run|execute|launch)\w*\b[^.;:]* in{_ARTICLE}"
)
COMPARES_WITH_HARDWARE = (
    rf"\b(?:like|in|of|than|affect\w*|imitat\w*|mimic\w*|similar to|compared (?:to|with)){_ARTICLE}"
)

# "and reduce" can continue a question ("how noise can add errors and reduce entanglement").
CHANGE = (
    r"(?:^|[,.;:] ?|\b(?:and|then|but|also|please) )"
    r"(?:increase|decrease|lower|raise|reduce|replace)\b"
)
QUESTION = r"\b(?:how|why|whether|(?:can|could|will|would)(?! (?:you|we|i)\b)|may|might)\b[^.;:]*$"

PI_ANGLE = (
    r"(-?)(\d{0,6}(?:\.\d{1,6})?) ?\*? ?(?<![a-z])(?:pi|π)(?![a-z])"
    r"(?: ?(?:/|over|divided by) ?(\d{1,6}))?"
)
DEGREES = r"(-?\d+(?:\.\d+)?) ?(?:°|degrees?\b|deg\b)"
RADIANS = r"(-?\d*\.?\d+) ?(?:radians?|rad)\b"
CODE_ANGLE = r"math\.pi(?: / (\d+))?"
ANGLE_TOLERANCE = 0.002  # in units of pi, so "0.785 radians" counts as pi/4

# The chance of an outcome, which the circuit decides, as opposed to an error rate in its code.
_VALUE = r"(\d+(?:\.\d+)? ?(?:%|percent\b)|(?<![\w.])\d*\.\d+)"
_OF_ERROR = r"(?! (?:of|that) (?:\w+ ){0,3}(?:errors?|noise|damping|decoherence|bit[ -]flip))"
CHANCES = [
    rf"{_VALUE} (?:probability|chance|odds|likelihood|heads|tails|each|of the time)\b{_OF_ERROR}",
    r"(?<!error )(?<!flip )(?<!noise )\b(?:probability|chance|odds|likelihood)"
    rf"(?: of (?!errors?\b|noise\b|flip)[a-z]\w*)?(?: of| is| at| =)? {_VALUE}",
]
DECIMAL = r"(?<![\w.])\d*\.\d+(?![\w.])"
PERCENT = r"(\d+(?:\.\d+)?) ?(?:%|percent\b)"
CODE_DECIMAL = r"(?<![\w.])\d*\.\d+"


def _count(text: str) -> int | None:
    """The number asked for, or None when it is only known to be some other amount."""
    digits = text.replace(",", "")
    return int(digits) if re.fullmatch(r"\d{1,9}", digits) else NUMBER_WORDS.get(text)


def _asks_for_other_shots(text: str, code: str) -> bool:
    allowed = {DEFAULT_SHOTS}
    if any(_count(found) not in allowed for pattern in SHOT_COUNTS for found in re.findall(pattern, text)):
        return True
    # "A single run" means this experiment once, not one shot.
    if any(_count(found) not in allowed | {1} for pattern in RUN_COUNTS for found in re.findall(pattern, text)):
        return True
    # "Two measurements" on two qubits describes the circuit.
    size = re.search(r"QuantumCircuit\((\d+)", code)
    qubits = {int(size.group(1))} if size else set()
    if any(_count(found) not in allowed | {1} | qubits for found in re.findall(MEASUREMENT_COUNT, text)):
        return True
    for between, times, multiple, twice in re.findall(REPEATS, text):
        count = 2 if twice else _count(times or multiple)
        # "Applying the Hadamard two times" describes a circuit with two Hadamards.
        if count not in allowed and not (re.search(HADAMARD_LAST, between) and count == code.count("qc.h(")):
            return True
    return False


def _asks_for_hardware(text: str) -> bool:
    for match in re.finditer(HARDWARE, text):
        before = text[: match.start()]
        mentioned = re.search(QUESTION, before) or re.search(COMPARES_WITH_HARDWARE, before)
        if re.search(RUNS_ON_HARDWARE, before) or not mentioned:
            return True
    return False


def _asks_for_a_change(text: str) -> bool:
    for match in re.finditer(CHANGE, text):
        continues = match.group().startswith((",", "and ", "but ", "also "))
        if not (continues and re.search(QUESTION, text[: match.start()])):
            return True
    return False


def _take_angles(text: str) -> tuple[list[float], str]:
    """Return the angles in the prompt, in units of pi, and the prompt without them."""
    angles = [float(degrees) / 180 for degrees in re.findall(DEGREES, text)]
    angles += [float(radians) / math.pi for radians in re.findall(RADIANS, text)]
    for sign, multiple, divisor in re.findall(PI_ANGLE, text):
        # No circuit has an angle divided by zero, so that stays unmatched.
        size = float(multiple or 1) / float(divisor or 1) if float(divisor or 1) else math.inf
        angles.append(-size if sign else size)
    for pattern in (DEGREES, RADIANS, PI_ANGLE):
        text = re.sub(pattern, " ", text)
    return angles, text


def _fraction(value: str) -> float:
    percent = re.match(PERCENT, value)
    return float(percent.group(1)) / 100 if percent else float(value)


def _asks_for_another_value(text: str, code: str) -> bool:
    in_code = {float(value) for value in re.findall(CODE_DECIMAL, code)}
    # Two Hadamards undo each other, so that outcome is certain; the other circuits split evenly.
    outcomes = {0.0, 1.0} if code.count("qc.h(0)") == 2 else {0.5}
    for pattern in CHANCES:
        if any(_fraction(value) not in outcomes | in_code for value in re.findall(pattern, text)):
            return True
        text = re.sub(pattern, " ", text)
    values = {float(value) for value in re.findall(DECIMAL, text)}
    if "noise_model" in code:
        values |= {float(value) / 100 for value in re.findall(PERCENT, text)}
    return bool(values - in_code)


def unmet_request(prompt_lower: str, code: str) -> tuple[str, str] | None:
    """Return (reason, hint) for the first request that `code` does not meet, or None."""
    text = re.sub(r"\s+", " ", prompt_lower)

    if _asks_for_hardware(text):
        return "This offline lab cannot use real quantum hardware", HARDWARE_HINT

    if _asks_for_other_shots(text, code):
        return "Your prompt asks for a number of shots, which this offline lab cannot set from a prompt", SHOTS_HINT

    if _asks_for_a_change(text):
        return "This offline lab cannot change a circuit from a prompt", EDIT_HINT

    for name, method, pattern in GATES:
        if re.search(pattern, text) and f"qc.{method}(" not in code:
            return f"Your prompt mentions the {name} gate, but the closest experiment does not use it", EDIT_HINT

    angles, text = _take_angles(text)
    code_angles = [1 / float(divisor or 1) for divisor in re.findall(CODE_ANGLE, code)]
    if any(all(abs(angle - known) > ANGLE_TOLERANCE for known in code_angles) for angle in angles):
        return "Your prompt mentions an angle that the closest experiment does not use", EDIT_HINT

    if _asks_for_another_value(text, code):
        return "Your prompt mentions a value that the closest experiment does not use", EDIT_HINT

    return None
