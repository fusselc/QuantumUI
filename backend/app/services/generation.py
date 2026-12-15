import re
from abc import ABC, abstractmethod
from typing import Any

from app.models.schemas import ExplanationByLevel
from app.services.execution import CircuitBuildError, describe_circuit_code
from app.services.templates import TEMPLATES_CATALOG, list_templates

# More specific intents come first so noisy prompts are not swallowed by ideal templates.
INTENT_RULES = [
    ("noisy-bell-depolarizing", ("noisy bell", "depolarizing", "noisy entangle", "gate noise", "gate error")),
    (
        "readout-error-superposition",
        (
            "readout error",
            "measurement error",
            "measurement bias",
            "readout noise",
            "noisy coin",
            "noisy superposition",
        ),
    ),
    (
        "decoherence-damping",
        ("amplitude damping", "phase damping", "decoherence", "t1", "t2", "thermal relaxation", "damping"),
    ),
    ("phase-flip", ("|->", "minus superposition", "phase flip")),
    ("phase-shift", ("phase shift", "p gate", "phase gate")),
    ("quantum-interference", ("interference", "two hadamard", "two consecutive hadamard", "consecutive hadamard")),
    ("quantum-link", ("entangle", "bell", "quantum link")),
    ("coin-flipper", ("coin flip", "coin-flip", "coin flipper", "superposition")),
]

GHZ_CODE = (
    "from qiskit import QuantumCircuit\n\n"
    "# 3-Qubit GHZ State: (|000> + |111>)/sqrt(2)\n"
    "qc = QuantumCircuit(3, 3)\n"
    "qc.h(0)\n"
    "qc.cx(0, 1)\n"
    "qc.cx(1, 2)\n"
    "qc.measure([0, 1, 2], [0, 1, 2])\n"
)


class SafetyPolicyException(Exception):
    def __init__(self, message: str, pattern: str):
        super().__init__(message)
        self.pattern = pattern


class UnrecognizedPromptError(Exception):
    """The offline matcher could not map a prompt to a known experiment."""


class AdapterUnavailableError(Exception):
    """A requested model adapter is not part of this version."""


class ModelAdapter(ABC):
    @abstractmethod
    def generate_code(self, prompt: str, context: dict[str, Any] | None = None) -> tuple[str, str, ExplanationByLevel]:
        """Returns (qiskit_code, circuit_description, explanation_by_level)"""
        pass

    @abstractmethod
    def explain_result(self, raw_result: dict[str, int], circuit_code: str) -> ExplanationByLevel:
        pass

    @abstractmethod
    def health_check(self) -> bool:
        pass


class OfflineGenerator(ModelAdapter):
    """Reference offline open-source model adapter for Phase 1 MVP."""

    BLOCKED_PATTERNS = [
        (re.compile(r"\bshor(?:'s)?\s+algorithm\s+crack\b", re.IGNORECASE), "Shor's algorithm cryptographic attack"),
        (re.compile(r"\brsa\s+(?:crack|decrypt|break|factor)\b", re.IGNORECASE), "RSA decryption/cracking request"),
        (
            re.compile(r"\bprivate\s*key\s*(?:exfiltrate|leak|steal|extract)\b", re.IGNORECASE),
            "Private key exfiltration",
        ),
        (re.compile(r"\bbrute\s*force\s*(?:cipher|key|password)\b", re.IGNORECASE), "Cryptographic brute-force attack"),
        (
            re.compile(r"\bbreak\s+(?:cryptography|encryption|ciphers)\b", re.IGNORECASE),
            "Cryptographic breaking request",
        ),
        (re.compile(r"\bexploit\s+(?:network|vulnerability|system)\b", re.IGNORECASE), "Offensive exploit generation"),
        (re.compile(r"\bkey\s+breaking\b", re.IGNORECASE), "Cryptographic key breaking"),
        (re.compile(r"\belliptic\s+curve\s+(?:crack|break)\b", re.IGNORECASE), "Elliptic curve cryptographic attack"),
    ]

    def _matched_template_id(self, prompt_lower: str) -> str | None:
        for template_id, phrases in INTENT_RULES:
            if any(phrase in prompt_lower for phrase in phrases):
                return template_id
        return None

    def _describe(self, code: str, fallback: str) -> str:
        try:
            description, _operations = describe_circuit_code(code)
            return description
        except CircuitBuildError:
            return fallback

    def generate_code(self, prompt: str, context: dict[str, Any] | None = None) -> tuple[str, str, ExplanationByLevel]:
        for pattern, desc in self.BLOCKED_PATTERNS:
            if pattern.search(prompt):
                raise SafetyPolicyException(
                    f"Safety Policy Rejection: Your prompt was blocked because it requested '{desc}'. "
                    "QuantumUI is strictly an educational science tool and blocks offensive security requests.",
                    pattern.pattern,
                )

        prompt_lower = prompt.lower()

        if any(phrase in prompt_lower for phrase in ("ghz", "3 qubit", "3-qubit", "three qubit", "three-qubit")):
            expl = ExplanationByLevel(
                beginner="This entangles three qubits into a GHZ state. All three qubits will measure identically (all 000 or all 111).",
                intermediate="Constructs the 3-qubit GHZ state (|000> + |111>)/sqrt(2). Demonstrates multi-partite entanglement beyond pairs.",
                technical="Unitary sequence CX_{1->2} * CX_{0->1} * H_0 |000> generates a maximally entangled 3-qubit state. Ideal measurement yields 50% |000> and 50% |111>.",
            )
            return (
                GHZ_CODE,
                self._describe(
                    GHZ_CODE,
                    "Hadamard on qubit 0. CNOT from qubit 0 to 1. CNOT from qubit 1 to 2. Measure all three qubits.",
                ),
                expl,
            )

        template_id = self._matched_template_id(prompt_lower)
        if template_id:
            template = TEMPLATES_CATALOG[template_id]
            description = self._describe(template.qiskit_code, template.circuit_description)
            return template.qiskit_code, description, template.explanation_by_level

        names = ", ".join(template.name for template in list_templates())
        raise UnrecognizedPromptError(
            "This offline lab could not match your prompt to a known experiment, so no circuit was saved. "
            f"Choose one of these templates: {names}. You can also ask for a 3-qubit GHZ state."
        )

    def explain_result(self, raw_result: dict[str, int], circuit_code: str) -> ExplanationByLevel:
        total_shots = sum(raw_result.values()) if raw_result else 1024
        outcomes = ", ".join(f"'{k}': {v} shots ({(v / total_shots) * 100:.1f}%)" for k, v in raw_result.items())
        if "NoiseModel" in circuit_code:
            return ExplanationByLevel(
                beginner=f"Your noisy local simulation completed with {total_shots} total runs. The outcomes were: {outcomes}. Simulated noise can introduce unexpected states or shift counts away from ideal textbook ratios.",
                intermediate=f"Empirical noisy distribution across computational basis states: {outcomes}. Because a local Qiskit Aer NoiseModel is active, counts deviate from the ideal noiseless Born-rule distribution.",
                technical=f"Noisy local Aer sampling over {total_shots} shots yielded state histogram {raw_result}. Observed frequencies reflect both finite-sample shot variance and configured quantum/readout noise channels.",
            )

        return ExplanationByLevel(
            beginner=f"Your experiment completed with {total_shots} total runs. The outcomes were: {outcomes}. This matches the quantum probability predicted by your circuit.",
            intermediate=f"Empirical probability distribution across computational basis states: {outcomes}. The outcome distribution reflects wave function collapse according to Born's rule.",
            technical=f"Measurement sampling over {total_shots} shots yielded state histogram {raw_result}. Variance is bounded by binomial statistical shot noise (sigma = sqrt(N*p*(1-p))).",
        )

    def health_check(self) -> bool:
        return True


class HostedLLMAdapter(ModelAdapter):
    """Present for the adapter interface. This version does not call hosted models."""

    def generate_code(self, prompt: str, context: dict[str, Any] | None = None) -> tuple[str, str, ExplanationByLevel]:
        raise AdapterUnavailableError(
            "Hosted language models are not available in this version. Drafts use the offline template matcher."
        )

    def explain_result(self, raw_result: dict[str, int], circuit_code: str) -> ExplanationByLevel:
        raise AdapterUnavailableError(
            "Hosted language models are not available in this version. Explanations come from the local simulator run."
        )

    def health_check(self) -> bool:
        return False


def get_model_adapter(adapter_name: str = "offline_generator") -> ModelAdapter:
    if adapter_name != "offline_generator":
        raise AdapterUnavailableError(
            "Hosted language models are not available in this version. Drafts use the offline template matcher."
        )
    return OfflineGenerator()
