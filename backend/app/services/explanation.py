from app.models.schemas import ExecutionResult, ExplanationByLevel
from app.services.generation import written_explanation

EDITED_BEFORE_RUN = (
    "You edited this circuit, so QuantumUI has no written explanation for it. Run it to see what it does."
)


def _run_facts(result: ExecutionResult) -> ExplanationByLevel:
    """Describe what a run produced, without claiming what the circuit demonstrates."""
    counts = result.raw_result or {}
    shots = sum(counts.values())
    outcomes = ", ".join(f"|{state}>: {n} shots ({n / shots * 100:.1f}%)" for state, n in counts.items())
    noise = result.noise_metadata

    if noise.enabled:
        operations = ", ".join(noise.noise_instructions) or "configured operations"
        return ExplanationByLevel(
            beginner=(
                f"You ran this on the local Qiskit Aer simulator {shots} times and saw {outcomes}. "
                f"A NoiseModel added simulated errors to {operations}, so the counts can differ from an ideal run."
            ),
            intermediate=(
                f"Over {shots} shots, the noisy local Aer simulation gave {outcomes}. {noise.summary} "
                "Noise channels change the outcome probabilities, so the counts can differ from ideal Born-rule values."
            ),
            technical=(
                f"Noisy sampling on the local simulator (N={shots}; noisy instructions: {operations}) gave {outcomes}. "
                f"{noise.summary} Differences from the ideal distribution can come from Kraus channels, readout "
                "assignment errors, and sampling variation, which is expected to scale as 1/sqrt(N)."
            ),
        )

    ideal = "This was an ideal simulation, so the counts include no hardware noise."
    return ExplanationByLevel(
        beginner=f"You ran this on the local Qiskit Aer simulator {shots} times and saw {outcomes}. {ideal}",
        intermediate=f"Over {shots} shots, the measured distribution was {outcomes}. {ideal}",
        technical=(
            f"Sampling on the local simulator (N={shots}) gave {outcomes}. {ideal} "
            "Sampling variation is expected to scale as 1/sqrt(N)."
        ),
    )


class ExplanationService:
    """Chooses explanation text by the exact code it sits beside (DEC-012)."""

    @staticmethod
    def before_run(code: str) -> ExplanationByLevel:
        return written_explanation(code) or ExplanationByLevel(
            beginner=EDITED_BEFORE_RUN,
            intermediate=EDITED_BEFORE_RUN,
            technical=EDITED_BEFORE_RUN,
        )

    @staticmethod
    def generate_explanation(circuit_code: str, result: ExecutionResult) -> ExplanationByLevel:
        facts = _run_facts(result)
        written = written_explanation(circuit_code)
        if written is None:
            return facts
        return ExplanationByLevel(
            beginner=f"{written.beginner} {facts.beginner}",
            intermediate=f"{written.intermediate} {facts.intermediate}",
            technical=f"{written.technical} {facts.technical}",
        )
