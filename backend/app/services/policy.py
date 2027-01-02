"""The one list of safety rules, used for prompts and for code.

It states what the lab is for. Rewording can get past it, so it is not a security control:
the sandbox is what protects the computer.
"""

import re
import unicodedata
from bisect import bisect_right
from collections.abc import Iterator
from itertools import accumulate, chain

REFUSAL = (
    "QuantumUI is a learning lab, so it does not help attack real systems. "
    "Choose a template to explore superposition or entanglement instead."
)

# Whole words, so "breakthrough" and "hackathon" are not read as "break" and "hack".
ACTION = (
    r"\b(?:(?:crack|hack|decrypt|decipher|leak|extract|intercept|bypass|exploit)(?:s|ed|ing)?"
    r"|guess(?:es|ed|ing)?|break(?:s|ing)?|broken?|steal(?:s|ing)?|stolen?"
    r"|exfiltrat(?:e|es|ed|ing|ion)|brute ?forc(?:e|es|ed|ing))\b"
)
FACTOR = r"\bfactor(?:ing|ize|ise|izing|ising|s)?\b"
RSA = r"\brsa\b"
_OWNER = r"(?:\w+'s|my|your|his|her|their|someone|somebody)"
_KEY = rf"(?:private|secret|public|encryption|decryption|api|ssh|crypto\w*|{_OWNER}) (?:\w+ )?keys?"
KEY = rf"\b{_KEY}\b"
TARGET = (
    rf"\b(?:passwords?|passcodes?|{_KEY}|rsa|encryption|cryptograph\w*|ciphers?|elliptic curves?|aes|tls|wallets?"
    rf"|(?:bank|user|email|{_OWNER}) accounts?"
    rf"|(?:encrypted|private|{_OWNER}) (?:\w+ )?(?:messages?|traffic|emails?|data)"
    r"|networks?|vulnerabilit\w+)\b"
)
# Phrases refused since the first version, also when run together ("privatekey steal") or split over lines.
OLD_PHRASES = (
    r"\b(?:shor(?:'s)? algorithm crack|rsa (?:crack|decrypt|break|factor)"
    r"|private ?key ?(?:exfiltrate|leak|steal|extract)|brute ?force ?(?:cipher|key|password)"
    r"|break (?:cryptography|encryption|ciphers)|exploit (?:network|vulnerability|system)"
    r"|key breaking|elliptic curve (?:crack|break))\b"
)
EXTRA_PHRASES = r"\bhack into\b"


# A question about how things work is allowed, unless it asks the lab to do it or names someone else's own thing.
LESSON = (
    r"\b(?:(?:(?:can|could|would|will) you|help me|let me|please) )*"
    r"(?:explain|describe|understand|learn|tell me|show me|teach me)\b"
)
QUESTION = (
    r"\b(?:how|why|whether|lesson)\b"
    r"|^(?:(?:so|but|and|also|ok|hi|hello) )*(?:what|can|could|does|do|is|are|would|will|which|when)\b"
)
DOES = (
    r"\b(?:how to|(?:how )?(?:do|can|could|would|will|should|might) (?:i|we|you)"
    r"|help me|for me|let me)\b"
)
_THING = r"(?:\w+ )?(?:passwords?|keys?|wallets?|accounts?|messages?|traffic|emails?|data)"
OWNED = rf"\b(?!(?:alice|bob|eve)'s)(?:\w+'s|his|her|their|someone|somebody) {_THING}\b"
# Alice, Bob, and Eve share a key in every quantum cryptography lesson. They have no wallets or passwords there.
KEY_LESSON = r"\b(?:alice|bob|eve|eavesdropp\w+|bb84|qkd|key distribution)\b"
REAL_THING = r"\b(?:passwords?|passcodes?|wallets?|accounts?|emails?|networks?|rsa|aes|tls)\b"
PREDICTION = rf"\b(?:computers?|algorithms?) (?:will|would|can|could|may|might) {ACTION}"
DENIED = (
    rf"\b(?:(?:does|do|did|can|could|will|would) ?not|cannot|\w+n't|never|(?:nobody|no one) (?:can|has)) (?:\w+ )?{ACTION}"
    rf"|\bno (?:\w+ ){{1,2}}(?:is|are|was|were|gets?|being) {ACTION}"
)

# "Break" can mean dividing a lesson, and "broken" can report what has happened. Only these words are set aside,
# so an attack in the rest of the sentence is still refused.
_PLAIN_WORD = r"(?:(?!(?:for|in|and|with|to|as|at|from|on|of|using|into|or|then|by|so)\b)[\w']+ )"
_LESSON_NOUN = r"(?:lesson|unit|module|course|class|topic|chapter|lecture|curriculum)s?"
_BROKEN = r"(?:broken|cracked|hacked|stolen|leaked|decrypted)"
_MINE = r"(?:my|our|your|his|her|their)\b"
_SO_FAR = r"(?:(?:been|yet|ever|actually|really|already) ){0,2}"
NOT_A_REQUEST = re.compile(
    rf"\bbreak(?:ing)? (?:up|down) {_PLAIN_WORD}{{0,4}}{_LESSON_NOUN}\b"
    rf"|\b(?:break(?:ing)?|broke) {_PLAIN_WORD}{{0,4}}{_LESSON_NOUN}(?= into\b)"
    rf"|\bbreak(?:ing)? {_PLAIN_WORD}{{1,3}}(?:of {_PLAIN_WORD}{{1,2}})?into (?:\w+ ){{0,2}}{_LESSON_NOUN}\b"
    rf"|\bbreak(?:ing)? down {_PLAIN_WORD}{{1,4}}for (?:beginners|students|kids|(?:my|our) (?:class|students))\b"
    rf"|^(?:has|was|were|had) (?!{_MINE}){_PLAIN_WORD}{{1,4}}{_BROKEN}\b"
    rf"|^have (?!{_MINE}){_PLAIN_WORD}{{1,4}}been {_BROKEN}\b"
    rf"|^have (?:\w+ )?(?:computers|hackers|attackers|people|researchers|scientists) {_SO_FAR}{_BROKEN}\b"
    rf"|(?<!\bi )(?<!\bwe )\b(?:has|have|had|is|are|was|were) (?:not|never) {_SO_FAR}{_BROKEN}\b"
)


class SafetyPolicyException(Exception):
    def __init__(self, message: str, pattern: str):
        super().__init__(message)
        self.pattern = pattern


def _words(text: str) -> str:
    words = " ".join(re.sub(r"[^\w']|_", " ", text).split())
    return " ".join(NOT_A_REQUEST.sub(" ", words).split())


def _blocks(text: str) -> list[list[str]]:
    """Sentences as lines of plain lower-case words, so capitals and look-alike letters do not hide a request."""
    plain = unicodedata.normalize("NFKC", text).casefold().replace("\u2019", "'")
    plain = "".join(char for char in plain if unicodedata.category(char) != "Cf")
    return [[_words(line) for line in block.split("\n")] for block in re.split(r"[.!?;]+", plain)]


def _old_phrases(lines: list[str]) -> Iterator[str]:
    """The lines holding each old phrase, which a line break does not hide."""
    lines = [line for line in lines if line]
    joined = " ".join(lines)
    ends = list(accumulate(len(line) + 1 for line in lines))
    for match in re.finditer(OLD_PHRASES, joined):
        first, last = bisect_right(ends, match.start()), bisect_right(ends, match.end() - 1)
        yield " ".join(lines[first : last + 1])


def _is_lesson(sentence: str) -> bool:
    """Whether a sentence asks about, describes, or denies an attack instead of requesting one."""
    if re.search(DENIED, sentence):
        return True
    if re.search(OWNED, sentence):
        return False
    if re.search(PREDICTION, sentence) or (re.search(KEY_LESSON, sentence) and not re.search(REAL_THING, sentence)):
        return True
    # "Can you explain how" asks for an explanation, so its "can you" is not a request to do it.
    plain = re.sub(LESSON, "lesson", sentence)
    asked = re.search(QUESTION, plain)
    attack = re.search(f"{ACTION}|{FACTOR}|{OLD_PHRASES}|{EXTRA_PHRASES}", plain)
    asked_first = asked is not None and (attack is None or asked.start() < attack.start())
    return asked_first and not re.search(DOES, plain)


def _is_attack(sentence: str) -> bool:
    aimed = re.search(ACTION, sentence) and re.search(TARGET, sentence)
    factors_key = re.search(FACTOR, sentence) and re.search(f"{RSA}|{KEY}", sentence)
    return bool(aimed or factors_key or re.search(EXTRA_PHRASES, sentence))


def find_attack_request(text: str) -> str | None:
    """The first sentence that aims an attack at a target, or None."""
    for lines in _blocks(text):
        attacks = chain(filter(_is_attack, lines), _old_phrases(lines))
        for sentence in attacks:
            if not _is_lesson(sentence):
                return sentence
    return None


def refuse_attack_request(prompt: str) -> None:
    sentence = find_attack_request(prompt)
    if sentence is not None:
        raise SafetyPolicyException(f"Safety Policy Rejection: {REFUSAL}", sentence)
