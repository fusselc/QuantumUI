"""Tell a request not to do something from a negative word about the learner or the explanation.

The offline lab cannot leave a part out of a circuit, so "a Bell state without entanglement" is refused.
"I don't understand entanglement" and "no math, please" are not about the circuit, so they are not.
"""

import re

NEGATION = re.compile(r"n't\b|\b(?:dont|not|no|never|without|avoid|instead|rather than|disentangl\w*|unentangl\w*)\b")
# Phrases that contain a negative word but ask for something the catalog can do.
HARMLESS_NEGATIONS = re.compile(
    r"\b(?:without|with no|no)\s+(?:any\s+)?noise\b|\bnoise[\s-]free\b|\bcontrolled[\s-]not\b|\bnot\s+gate\b"
)
_EXPLANATION = (
    r"(?:explanations?|explain\w*|tricks?|jargon|math(?:s|ematics)?|equations?|formulas?|code|python|qiskit"
    r"|complicated|complex|hard|difficult|confusing|technical|fancy|boring|long|words|theory|details?)\b"
)
# Negative words about the learner or the explanation, not about the circuit.
LEARNER_NEGATIONS = re.compile(
    r"^(?:no|nope)\s*[,.!;:]|\bnever mind(?=\s*[,.!;:]|\s+just\b)"
    rf"|\b(?:without|with no|no)\s+(?:(?:any|the|too much|much)\s+)?{_EXPLANATION}"
    r"|\b(?:(?:is|are)\s+not|isn't|aren't|not)\s+working\b"
    r"|\bnot\s+(?:an?\s+|the\s+)?(?:ghz|bell|coin[\s-](?:flip|toss))(?:\s+states?)?\b"
    r"|\b(?:has|have|is|are|was|were)(?:\s+(?:not|never)|n't)\s+(?:yet\s+)?(?:been\s+)?(?:broken|cracked)\b"
    rf"|(?:\bnot|n't)\s+(?:be\s+)?(?:too|very|so|overly)\s+{_EXPLANATION}"
)
_UNSURE = (
    r"\b(?:i(?:'m|\s+am)\s+not\s+(?:(?:very|really|too|so)\s+)?(?:sure|familiar|comfortable|clear|certain)"
    r"|i\s+(?:don't|dont|do not|can't|cannot|didn't|did not|never)"
    r"\s+(?:(?:really|fully|quite)\s+)?(?:understand|know|get|see|tell|remember|learn|wait)"
    r"|i(?:'ve|\s+have)?\s+(?:never|not)\s+(?:seen|used|tried|heard\s+of|learned|studied)"
    r"|did(?:n't|\s+not)\s+(?:learn|study|understand)"
    r"|i(?:'ve|\s+have)\s+no\s+(?:idea|clue|experience|background|knowledge))\b"
)
UNSURE = re.compile(_UNSURE)
UNSURE_CLAUSE = re.compile(rf"{_UNSURE}[^,.;:!?]*?(?:[,.;:!?]|\b(?:but|so)\b|$)")

_PART = (
    r"\b(?:(?:dis|un)?entangl\w*|bell|ghz|superpos\w*|coins?|flip\w*|toss\w*|(?:qu?)?bits?|gates?|hadamards?|[sc]not|cx|swap"
    r"|measur\w*|nois[ey]\w*|errors?|interfer\w*|phases?|decoher\w*|damping|link\w*|correlat\w*|random\w*|collaps\w*"
    r"|rotat\w*|angles?|shots?|wires?|circuits?|second|first|third|last|heads|tails|fair|[01]{2,3})\b"
)
_LEAVE_OUT = re.compile(r"without|avoid|instead|rather than|\w*entangl\w*")
_MAKE = re.compile(r"\s+(?:make|create|build|show|use|run|do|add|include|give|generate|apply|draw)\b")
_TELLS_LAB = re.compile(r"(?<!\bi )\b(?:don't|dont|do not|never)$")
_UNWANTED = re.compile(r"\s+(?:be\s+)?(?:wanted|needed|allowed|required|necessary|included|used|measured)\b")
# "Why don't I get 50/50?" asks about a result. "Why don't you skip it?" and "why not skip it?" are requests.
_ASKS_WHY = re.compile(r"\W*(?:(?:so|but|and)\s+)?(?:why(?!\s+(?:not|don't\s+(?:you|we)))|how come)\b")
_ASKS_IF = re.compile(r"\W*(?:is|are|does|was)n't")
_CLAUSE_END = re.compile(r"[,.;:!?()\n]|\b(?:just|but|so)\b")


def _clause(text: str, start: int, end: int) -> tuple[str, str]:
    """The words before and after a negative word, up to the nearest clause breaks."""
    before = _CLAUSE_END.split(text[:start])[-1]
    return before, _CLAUSE_END.split(text[end:], maxsplit=1)[0]


def _about_circuit(word: str, before: str, after: str) -> bool:
    if _LEAVE_OUT.fullmatch(word):
        return word in ("instead", "rather than") or "entangl" in word or re.search(_PART, after) is not None
    if re.match(r"\s+(?:\w+\s+)?entangl", after):
        return True
    if _ASKS_WHY.match(before + word + after) or _ASKS_IF.fullmatch(before + word):
        return False
    if _UNWANTED.match(after) and re.search(_PART, before):
        return True
    if _TELLS_LAB.search(before + word) and _MAKE.match(after) and not re.search(_EXPLANATION, after):
        return True
    return not after.strip() or re.search(_PART, after) is not None


def refuses_part_of_circuit(text: str) -> bool:
    """Whether a negative word applies to the circuit, which this lab cannot change from a prompt."""
    text = HARMLESS_NEGATIONS.sub(" ", text)
    return any(
        _about_circuit(match.group(), *_clause(text, match.start(), match.end())) for match in NEGATION.finditer(text)
    )


def clauses_after_negation(text: str) -> list[str]:
    """What follows each negated clause, which must be judged without that negative word."""
    parts = [_CLAUSE_END.split(text[match.end() :], maxsplit=1)[1:] for match in NEGATION.finditer(text)]
    return [part[0] for part in parts if part]
