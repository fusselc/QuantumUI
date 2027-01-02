import { describe, expect, it } from 'vitest';
import { GLOSSARY, splitTerms } from '../glossary';

const termsIn = (text: string) =>
  splitTerms(text).flatMap((part) => (typeof part === 'string' ? [] : [`${part.text}:${part.entry.name}`]));

describe('splitTerms', () => {
  it('marks only the first use of a term, in any form', () => {
    expect(termsIn('A qubit and another qubit, then two Qubits.')).toEqual(['qubit:Qubit']);
    expect(termsIn('Entangle them. Entanglement links results.')).toEqual(['Entangle:Entangled']);
  });

  it('prefers the longer term', () => {
    expect(termsIn('A NoiseModel added errors.')).toEqual(['NoiseModel:NoiseModel']);
    expect(termsIn('the local Qiskit Aer simulator')).toEqual(['Qiskit Aer:Qiskit Aer']);
    expect(termsIn('an ideal Bell state')).toEqual(['Bell state:Bell state']);
  });

  it('ignores terms inside other words', () => {
    expect(termsIn('Investigate a phased, noiseless snapshot.')).toEqual([]);
  });

  it.each(['', 'No terms here.', 'Qubit', 'A qubit in superposition: |0> at 50.0% (512 shots), 100% "noise".'])(
    'gives back the exact text of "%s"',
    (text) => {
      expect(splitTerms(text).map((part) => (typeof part === 'string' ? part : part.text)).join('')).toBe(text);
    }
  );

  it('finds every entry by its own name', () => {
    expect(GLOSSARY).toHaveLength(14);
    for (const entry of GLOSSARY) expect(termsIn(entry.name)).toEqual([`${entry.name}:${entry.name}`]);
  });
});
