export interface GlossaryEntry {
  name: string;
  /** Lower-case forms to look for, as regular expression alternatives. */
  pattern: string;
  definition: string;
}

/** Terms that beginner explanations use. Keep each definition to a few plain sentences. */
export const GLOSSARY: GlossaryEntry[] = [
  {
    name: 'Qubit',
    pattern: 'qubit|qubits',
    definition: 'The quantum version of a bit. A bit is 0 or 1. A qubit can also be in a combination of both until it is measured.',
  },
  {
    name: 'Superposition',
    pattern: 'superposition',
    definition: 'A combination of 0 and 1. Measuring it gives just one of them, with a probability set by the combination.',
  },
  {
    name: 'Entangled',
    pattern: 'entangle|entangles|entangled|entanglement',
    definition: 'Entangled qubits have linked results, so measuring one tells you about the other. This cannot be used to send a message.',
  },
  {
    name: 'Phase',
    pattern: 'phase',
    definition: 'A part of a quantum state that you cannot see by measuring it directly. It changes what happens when states combine later.',
  },
  {
    name: 'Bloch Sphere',
    pattern: 'bloch sphere',
    definition: 'A way to draw one qubit as a point on a ball, with 0 at the top and 1 at the bottom.',
  },
  {
    name: 'Hadamard',
    pattern: 'hadamard',
    definition: 'A gate that turns 0 or 1 into an equal combination of both. Using it twice in a row brings the qubit back.',
  },
  {
    name: 'Gate',
    pattern: 'gate|gates',
    definition: 'One step that changes qubits, like an instruction in a program.',
  },
  {
    name: 'Noise',
    pattern: 'noise',
    definition: 'Unwanted errors that change results. Real quantum computers have it. A simulator can leave it out, or add it on purpose to show its effect.',
  },
  {
    name: 'NoiseModel',
    pattern: 'noisemodel',
    definition: 'The Qiskit setting that tells the simulator which errors to add, and how often.',
  },
  {
    name: 'Bell state',
    pattern: 'bell state',
    definition: 'Two entangled qubits. In the one used here, both give the same result when there is no noise.',
  },
  {
    name: 'GHZ state',
    pattern: 'ghz state',
    definition: 'Three or more entangled qubits that all give the same result when there is no noise.',
  },
  {
    name: 'Histogram',
    pattern: 'histogram',
    definition: 'A bar chart of how often each result came up.',
  },
  {
    name: 'Qiskit Aer',
    pattern: 'qiskit aer',
    definition: 'The program that imitates a quantum computer on an ordinary one.',
  },
  {
    name: 'Shots',
    pattern: 'shots',
    definition: 'How many times the circuit is run and measured. More shots give a steadier picture of the probabilities.',
  },
];

// Longest first, so "Qiskit Aer" or "entanglement" is not cut short by a shorter match.
const ANY_TERM = GLOSSARY.flatMap((entry) => entry.pattern.split('|'))
  .sort((a, b) => b.length - a.length)
  .join('|');

function entryFor(text: string): GlossaryEntry {
  const entry = GLOSSARY.find(({ pattern }) => pattern.split('|').includes(text.toLowerCase()));
  if (!entry) throw new Error(`No glossary entry for "${text}"`);
  return entry;
}

export const SHOTS = entryFor('shots');

export type TextPart = string | { text: string; entry: GlossaryEntry };

/** Splits text at the first use of each term. Joining the parts gives the text back. */
export function splitTerms(text: string): TextPart[] {
  const parts: TextPart[] = [];
  const seen = new Set<string>();
  let end = 0;
  for (const match of text.matchAll(new RegExp(`\\b(?:${ANY_TERM})\\b`, 'gi'))) {
    const entry = entryFor(match[0]);
    if (seen.has(entry.name)) continue;
    seen.add(entry.name);
    if (match.index > end) parts.push(text.slice(end, match.index));
    parts.push({ text: match[0], entry });
    end = match.index + match[0].length;
  }
  if (end < text.length) parts.push(text.slice(end));
  return parts;
}
