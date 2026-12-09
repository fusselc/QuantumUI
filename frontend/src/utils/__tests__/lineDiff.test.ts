import { describe, it, expect } from 'vitest';
import { computeLineDiff, formatDiffSummary, splitCodeLines } from '../lineDiff';

describe('lineDiff utility', () => {
  it('reports zero changes for identical code and normalizes CRLF / trailing newline', () => {
    const lfCode = 'from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nqc.h(0)\n';
    const crlfCode = 'from qiskit import QuantumCircuit\r\nqc = QuantumCircuit(1, 1)\r\nqc.h(0)';

    const diff = computeLineDiff(lfCode, crlfCode);
    expect(diff.hasChanges).toBe(false);
    expect(diff.addedCount).toBe(0);
    expect(diff.removedCount).toBe(0);
    expect(diff.unchangedCount).toBe(3);
    expect(diff.lines.map((l) => l.oldLineNumber)).toEqual([1, 2, 3]);
    expect(diff.lines.map((l) => l.newLineNumber)).toEqual([1, 2, 3]);
    expect(formatDiffSummary(diff)).toBe('No changes between these versions');
  });

  it('tracks pure line additions with null oldLineNumber', () => {
    const base = 'qc = QuantumCircuit(1, 1)\nqc.measure(0, 0)\n';
    const updated = 'qc = QuantumCircuit(1, 1)\nqc.h(0)\nqc.z(0)\nqc.measure(0, 0)\n';

    const diff = computeLineDiff(base, updated);
    expect(diff.hasChanges).toBe(true);
    expect(diff.addedCount).toBe(2);
    expect(diff.removedCount).toBe(0);
    expect(diff.unchangedCount).toBe(2);
    expect(formatDiffSummary(diff)).toBe('+2 lines added, -0 lines removed');

    const addedLines = diff.lines.filter((line) => line.type === 'added');
    expect(addedLines).toEqual([
      { type: 'added', content: 'qc.h(0)', oldLineNumber: null, newLineNumber: 2 },
      { type: 'added', content: 'qc.z(0)', oldLineNumber: null, newLineNumber: 3 },
    ]);
  });

  it('tracks pure line removals with null newLineNumber', () => {
    const base = 'qc = QuantumCircuit(1, 1)\nqc.x(0)\nqc.h(0)\nqc.measure(0, 0)\n';
    const updated = 'qc = QuantumCircuit(1, 1)\nqc.measure(0, 0)\n';

    const diff = computeLineDiff(base, updated);
    expect(diff.hasChanges).toBe(true);
    expect(diff.addedCount).toBe(0);
    expect(diff.removedCount).toBe(2);
    expect(diff.unchangedCount).toBe(2);
    expect(formatDiffSummary(diff)).toBe('+0 lines added, -2 lines removed');

    const removedLines = diff.lines.filter((line) => line.type === 'removed');
    expect(removedLines).toEqual([
      { type: 'removed', content: 'qc.x(0)', oldLineNumber: 2, newLineNumber: null },
      { type: 'removed', content: 'qc.h(0)', oldLineNumber: 3, newLineNumber: null },
    ]);
  });

  it('emits removed lines before added lines on replacements and formats singular/plural counts', () => {
    const base = 'from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nqc.h(0)\nqc.measure(0, 0)\n';
    const updated = 'from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nqc.x(0)\nqc.measure(0, 0)\n';

    const diff = computeLineDiff(base, updated);
    expect(diff.addedCount).toBe(1);
    expect(diff.removedCount).toBe(1);
    expect(diff.unchangedCount).toBe(3);
    expect(formatDiffSummary(diff)).toBe('+1 line added, -1 line removed');
    expect(diff.lines.map((l) => `${l.type}:${l.content}`)).toEqual([
      'unchanged:from qiskit import QuantumCircuit',
      'unchanged:qc = QuantumCircuit(1, 1)',
      'removed:qc.h(0)',
      'added:qc.x(0)',
      'unchanged:qc.measure(0, 0)',
    ]);
  });

  it('handles empty strings cleanly', () => {
    expect(splitCodeLines('')).toEqual([]);
    const fromEmpty = computeLineDiff('', 'qc.h(0)\n');
    expect(fromEmpty.addedCount).toBe(1);
    expect(fromEmpty.removedCount).toBe(0);

    const toEmpty = computeLineDiff('qc.h(0)\n', '');
    expect(toEmpty.addedCount).toBe(0);
    expect(toEmpty.removedCount).toBe(1);
  });
});
