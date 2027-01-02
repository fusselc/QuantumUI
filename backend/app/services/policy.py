"""The one list of safety rules, used for prompts and for code.

It states what the lab is for. Rewording can get past it, so it is not a security control:
the sandbox is what protects the computer.
"""

import re
import unicodedata

REFUSAL = (
    "QuantumUI is a learning lab, so it does not help attack real systems. "
    "You can ask how quantum computing affects encryption, or choose a template to explore "
    "superposition or entanglement."
)

ACTION = (
    r"\b(?:crack|break|broke|steal|stole|hack|decrypt|decipher|exfiltrat|leak|extract|intercept"
    r"|brute ?forc|guess|bypass|exploit)\w*\b"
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
# Phrases refused since the first version that do not pair an action with a target.
LEGACY = (
    r"\bshor(?:'s)? algorithm crack\b|\bkey breaking\b"
    r"|\bbrute ?force (?:cipher|key|password)\b|\bexploit system\b"
)

# A question about how things work is allowed, unless it asks the lab to do it or names someone's own thing.
ASKS = (
    r"^(?:(?:so|but|and|also|ok|hi|hello|please) )*"
    r"(?:(?:explain|describe|tell me|show me|teach me|i wonder|i want to (?:know|understand)) )?"
    r"(?:how|why|what|whether|can|could|does|do|is|are|would|will|which|when)\b"
)
DOES = (
    r"\b(?:how to|(?:how )?(?:do|can|could|would|will|should|might) (?:i|we|you)"
    r"|help me|for me|let me)\b"
)
OWNED = rf"\b{_OWNER} (?:\w+ )?(?:passwords?|keys?|wallets?|accounts?|messages?|traffic|emails?|data)\b"


class SafetyPolicyException(Exception):
    def __init__(self, message: str, pattern: str):
        super().__init__(message)
        self.pattern = pattern


def _sentences(text: str) -> list[str]:
    """Plain lower-case words, so capitals, look-alike letters, and punctuation do not hide a request."""
    plain = unicodedata.normalize("NFKC", text).casefold().replace("\u2019", "'")
    plain = "".join(char for char in plain if unicodedata.category(char) != "Cf")
    return [" ".join(re.sub(r"[^\w']|_", " ", part).split()) for part in re.split(r"[.!?;\n]+", plain)]


def find_attack_request(text: str) -> str | None:
    """The first sentence that aims an attack at a target, or None."""
    for sentence in _sentences(text):

        def has(pattern: str, sentence: str = sentence) -> bool:
            return re.search(pattern, sentence) is not None

        attacks = (has(ACTION) and has(TARGET)) or (has(FACTOR) and (has(RSA) or has(KEY))) or has(LEGACY)
        learning = has(ASKS) and not has(DOES) and not has(OWNED)
        if attacks and not learning:
            return sentence
    return None


def refuse_attack_request(prompt: str) -> None:
    sentence = find_attack_request(prompt)
    if sentence is not None:
        raise SafetyPolicyException(f"Safety Policy Rejection: {REFUSAL}", sentence)
