import re
from collections.abc import Mapping
from typing import Any

from app.models.schemas import ExplanationByLevel
from app.services.adapters import AdapterHealth, AdapterUnavailableError, GenerationDraft
from app.services.execution import CircuitBuildError, describe_circuit_view_code
from app.services.prompt_fit import NUMBER_WORDS, unmet_request
from app.services.sandbox_contract import SandboxCircuitView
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
            "noisy quantum coin",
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
    (
        "coin-flipper",
        ("coin flip", "coin-flip", "coin flipper", "quantum coin", "flip a coin", "coin toss", "superposition"),
    ),
]

_NUMBER = r"\d+|" + "|".join(NUMBER_WORDS)
QUBIT_COUNT = re.compile(rf"\b({_NUMBER})[\s-]+(?:(?:entangled|separate|physical|logical)\s+)?qubits?\b")
GHZ_SIZE = re.compile(r"\bghz[\s-]?(\d+)\b")
# "2-qubit gate error" describes the size of a gate, not of the circuit.
GATE_SIZE = re.compile(
    r"\b(?:1|one|single|2|two)[\s-]qubit(?:\s+and\s+(?:2|two)[\s-]qubit)?(?=\s+(?:depolarizing|gate))"
)
# Phrases that contain a negative word but ask for something the catalog can do.
HARMLESS_NEGATIONS = re.compile(
    r"\b(?:without|with no|no)\s+(?:any\s+)?noise\b|\bnoise[\s-]free\b|\bcontrolled[\s-]not\b|\bnot\s+gate\b"
)
NEGATION = re.compile(r"n't\b|\b(?:dont|not|no|never|without|avoid|instead|rather than|disentangl\w*|unentangl\w*)\b")
NOISE_REQUEST = re.compile(r"\b(?:nois(?:e|y)|errors?)\b")

GHZ_CODE = (
    "from qiskit import QuantumCircuit\n\n"
    "# 3-Qubit GHZ State: (|000> + |111>)/sqrt(2)\n"
    "qc = QuantumCircuit(3, 3)\n"
    "qc.h(0)\n"
    "qc.cx(0, 1)\n"
    "qc.cx(1, 2)\n"
    "qc.measure([0, 1, 2], [0, 1, 2])\n"
)

GHZ_EXPLANATION = ExplanationByLevel(
    beginner="This entangles three qubits into a GHZ state. All three qubits will measure identically (all 000 or all 111).",
    intermediate="Constructs the 3-qubit GHZ state (|000> + |111>)/sqrt(2). Demonstrates multi-partite entanglement beyond pairs.",
    technical="Unitary sequence CX_{1->2} * CX_{0->1} * H_0 |000> generates a maximally entangled 3-qubit state. Ideal measurement yields 50% |000> and 50% |111>.",
)
OFFLINE_ADAPTER_ID = "offline_generator"
HOSTED_ADAPTER_ID = "hosted_llm"

# GHZ is built into the matcher and has no catalog template of its own.
GHZ_EXPERIMENT_ID = "ghz-3qubit"


def matched_experiment_id(code: str) -> str | None:
    """Return the known experiment that this generated code belongs to, if any."""
    if code == GHZ_CODE:
        return GHZ_EXPERIMENT_ID
    return next((t.template_id for t in list_templates() if t.qiskit_code == code), None)


def written_explanation(code: str) -> ExplanationByLevel | None:
    """Return the reviewed explanation for this exact code, or None once it has been edited."""
    if code == GHZ_CODE:
        return GHZ_EXPLANATION
    return next((t.explanation_by_level for t in list_templates() if t.qiskit_code == code), None)


class SafetyPolicyException(Exception):
    def __init__(self, message: str, pattern: str):
        super().__init__(message)
        self.pattern = pattern


class UnrecognizedPromptError(Exception):
    """The offline matcher could not map a prompt to a known experiment."""


class OfflineGenerator:
    """Reference offline open-source model adapter for Phase 1 MVP."""

    adapter_id = OFFLINE_ADAPTER_ID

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
            # A phrase must start a word, so "p gate" does not match "swap gate".
            if any(re.search(rf"(?<!\w){re.escape(phrase)}", prompt_lower) for phrase in phrases):
                return template_id
        return None

    def _requested_qubit_counts(self, prompt_lower: str) -> set[int]:
        text = GATE_SIZE.sub(" ", prompt_lower)
        found = QUBIT_COUNT.findall(text) + GHZ_SIZE.findall(text)
        return {NUMBER_WORDS[value] if value in NUMBER_WORDS else int(value) for value in found}

    def _refusal(self, reason: str, hint: str = "") -> UnrecognizedPromptError:
        names = ", ".join(template.name for template in list_templates())
        return UnrecognizedPromptError(
            f"{reason}, so no circuit was saved. {hint}{' ' if hint else ''}Choose one of these templates: {names}. "
            "You can also ask for a 3-qubit GHZ state."
        )

    def _check_circuit_fits_prompt(self, code: str, prompt_lower: str) -> None:
        """Refuse when the matched circuit would silently ignore part of the request."""
        size = re.search(r"QuantumCircuit\((\d+)", code)
        circuit_qubits = int(size.group(1)) if size else 0
        counts = self._requested_qubit_counts(prompt_lower)
        if counts - {circuit_qubits}:
            asked = ", ".join(str(count) for count in sorted(counts))
            raise self._refusal(
                f"The closest experiment uses {circuit_qubits} qubit(s), but your prompt mentions {asked}"
            )
        if NOISE_REQUEST.search(HARMLESS_NEGATIONS.sub(" ", prompt_lower)) and "noise_model" not in code:
            raise self._refusal(
                "Your prompt mentions noise, but this offline lab has no noisy version of that experiment"
            )
        unmet = unmet_request(prompt_lower, code)
        if unmet:
            raise self._refusal(*unmet)

    def _describe_with_view(self, code: str, fallback: str) -> tuple[str, SandboxCircuitView | None]:
        try:
            view = describe_circuit_view_code(code)
            return view.description, view
        except CircuitBuildError:
            return fallback, None

    def generate_code(self, prompt: str, context: Mapping[str, Any] | None = None) -> GenerationDraft:
        del context
        for pattern, desc in self.BLOCKED_PATTERNS:
            if pattern.search(prompt):
                raise SafetyPolicyException(
                    f"Safety Policy Rejection: Your prompt was blocked because it requested '{desc}'. "
                    "QuantumUI is strictly an educational science tool and blocks offensive security requests.",
                    pattern.pattern,
                )

        prompt_lower = prompt.lower().replace("\u2019", "'")

        if NEGATION.search(HARMLESS_NEGATIONS.sub(" ", prompt_lower)):
            raise self._refusal("This offline lab cannot follow instructions such as 'not' or 'without'")

        entangles_three = (
            "entangle" in prompt_lower
            and "bell" not in prompt_lower
            and 3 in self._requested_qubit_counts(prompt_lower)
        )
        if re.search(r"\bghz", prompt_lower) or entangles_three:
            description, view = self._describe_with_view(
                GHZ_CODE,
                "Hadamard on qubit 0. CNOT from qubit 0 to 1. CNOT from qubit 1 to 2. Measure all three qubits.",
            )
            self._check_circuit_fits_prompt(GHZ_CODE, prompt_lower)
            return GenerationDraft(
                code=GHZ_CODE,
                circuit_description=description,
                explanation_by_level=GHZ_EXPLANATION,
                confidence_notes="Matched the built-in 3-qubit GHZ example.",
                adapter_id=self.adapter_id,
                circuit_view=view,
            )

        template_id = self._matched_template_id(prompt_lower)
        if template_id:
            template = TEMPLATES_CATALOG[template_id]
            self._check_circuit_fits_prompt(template.qiskit_code, prompt_lower)
            description, view = self._describe_with_view(template.qiskit_code, template.circuit_description)
            return GenerationDraft(
                code=template.qiskit_code,
                circuit_description=description,
                explanation_by_level=template.explanation_by_level,
                confidence_notes="Matched a reviewed offline template.",
                adapter_id=self.adapter_id,
                circuit_view=view,
            )

        names = ", ".join(template.name for template in list_templates())
        raise UnrecognizedPromptError(
            "This offline lab could not match your prompt to a known experiment, so no circuit was saved. "
            f"Choose one of these templates: {names}. You can also ask for a 3-qubit GHZ state."
        )

    def generate_code_with_view(
        self,
        prompt: str,
        context: Mapping[str, Any] | None = None,
    ) -> tuple[str, SandboxCircuitView | None, str, ExplanationByLevel]:
        draft = self.generate_code(prompt, context)
        return draft.code, draft.circuit_view, draft.circuit_description, draft.explanation_by_level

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
            beginner=f"Your experiment completed with {total_shots} total runs. The outcomes were: {outcomes}.",
            intermediate=f"Empirical probability distribution across computational basis states: {outcomes}. The outcome distribution reflects wave function collapse according to Born's rule.",
            technical=f"Measurement sampling over {total_shots} shots yielded state histogram {raw_result}. Variance is bounded by binomial statistical shot noise (sigma = sqrt(N*p*(1-p))).",
        )

    def health_check(self) -> AdapterHealth:
        return AdapterHealth(
            adapter_id=self.adapter_id,
            available=True,
            status="ready",
            detail="Offline template matcher is ready.",
        )


class HostedLLMAdapter:
    """Present for the adapter interface. This version does not call hosted models."""

    adapter_id = HOSTED_ADAPTER_ID

    def generate_code(self, prompt: str, context: Mapping[str, Any] | None = None) -> GenerationDraft:
        del prompt, context
        raise AdapterUnavailableError(
            "Hosted language models are not available in this version. Drafts use the offline template matcher."
        )

    def explain_result(self, raw_result: dict[str, int], circuit_code: str) -> ExplanationByLevel:
        del raw_result, circuit_code
        raise AdapterUnavailableError(
            "Hosted language models are not available in this version. Explanations come from the local simulator run."
        )

    def health_check(self) -> AdapterHealth:
        return AdapterHealth(
            adapter_id=self.adapter_id,
            available=False,
            status="unavailable",
            detail="Hosted language models are not available in this version.",
        )


def get_model_adapter(adapter_name: str = "offline_generator") -> OfflineGenerator:
    from app.services.registry import get_generation_adapter

    adapter = get_generation_adapter(adapter_name)
    if not isinstance(adapter, OfflineGenerator):
        raise AdapterUnavailableError(
            "Hosted language models are not available in this version. Drafts use the offline template matcher."
        )
    return adapter
