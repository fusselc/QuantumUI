import { describe, it, expect } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { CodeDiffPanel } from '../CodeDiffPanel';
import { CodeVersionEntry } from '../../types';
import { expectNoAxeViolations } from '../../test/axe';

const v1Code = [
  'from qiskit import QuantumCircuit',
  'qc = QuantumCircuit(2, 2)',
  'qc.h(0)',
  'qc.cx(0, 1)',
  'qc.measure([0, 1], [0, 1])',
].join('\n');

const v2Code = [
  'from qiskit import QuantumCircuit',
  'qc = QuantumCircuit(2, 2)',
  'qc.x(0)',
  'qc.h(0)',
  'qc.cx(0, 1)',
  'qc.measure([0, 1], [0, 1])',
].join('\n');

const v3Code = [
  'from qiskit import QuantumCircuit',
  'qc = QuantumCircuit(2, 2)',
  'qc.x(0)',
  'qc.h(0)',
  'qc.cx(0, 1)',
  'qc.z(1)',
  'qc.measure([0, 1], [0, 1])',
].join('\n');

const singleVersionHistory: CodeVersionEntry[] = [
  { version: 1, code: v1Code, author: 'ai', timestamp: '2026-12-03T23:00:00Z' },
];

const multiVersionHistory: CodeVersionEntry[] = [
  { version: 1, code: v1Code, author: 'ai', timestamp: '2026-12-03T23:00:00Z' },
  { version: 2, code: v2Code, author: 'user', timestamp: '2026-12-03T23:01:00Z' },
  { version: 3, code: v3Code, author: 'user', timestamp: '2026-12-03T23:02:00Z' },
];

describe('CodeDiffPanel', () => {
  it('renders guidance and AI provenance when only v1 exists with no edits, with zero axe violations', async () => {
    const { container } = render(
      <CodeDiffPanel versions={singleVersionHistory} currentCode={v1Code} />
    );

    expect(screen.getByText(/what changed\? \(code diff\)/i)).toBeInTheDocument();
    expect(screen.getByText(/ai-generated draft/i)).toBeInTheDocument();
    expect(screen.getByText(/edit the qiskit code above/i)).toBeInTheDocument();
    expect(screen.queryByRole('table')).not.toBeInTheDocument();

    await expectNoAxeViolations(container);
  });

  it('defaults to v1 vs unsaved editor draft when the user edits code and passes axe checks', async () => {
    const editedDraft = v1Code.replace('qc.h(0)', 'qc.x(0)\nqc.h(0)');
    const { container } = render(
      <CodeDiffPanel versions={singleVersionHistory} currentCode={editedDraft} />
    );

    expect(screen.getByLabelText(/base version/i)).toHaveValue('v1');
    expect(screen.getByLabelText(/compared version/i)).toHaveValue('draft');
    expect(screen.getByRole('status')).toHaveTextContent('+1 line added, -0 lines removed');

    expect(screen.getByText('AI-Generated Draft')).toBeInTheDocument();
    expect(screen.getByText('Edited by You (Unsaved)')).toBeInTheDocument();

    const table = screen.getByRole('table', {
      name: /line-by-line qiskit code diff between v1 and unsaved draft/i,
    });
    const addedRow = within(table).getByText('qc.x(0)').closest('tr');
    expect(addedRow).not.toBeNull();
    expect(addedRow).toHaveTextContent('+');
    expect(addedRow).toHaveTextContent('Added');

    await expectNoAxeViolations(container);
  });

  it('compares saved versions (defaulting to previous vs latest), supports selector switching, and passes axe checks', async () => {
    const user = userEvent.setup();
    const { container } = render(
      <CodeDiffPanel versions={multiVersionHistory} currentCode={v3Code} />
    );

    const baseSelect = screen.getByLabelText(/base version/i);
    const compareSelect = screen.getByLabelText(/compared version/i);
    expect(baseSelect).toHaveValue('v2');
    expect(compareSelect).toHaveValue('v3');
    expect(screen.getByRole('status')).toHaveTextContent('+1 line added, -0 lines removed');

    // Switch Base to v1 (AI) vs v3 (User): +2 lines added
    await user.selectOptions(baseSelect, 'v1');
    expect(screen.getByRole('status')).toHaveTextContent('+2 lines added, -0 lines removed');
    expect(screen.getByText('AI-Generated Draft')).toBeInTheDocument();
    expect(screen.getByText('Edited by You')).toBeInTheDocument();

    const table = screen.getByRole('table');
    expect(within(table).getByText('qc.x(0)')).toBeInTheDocument();
    expect(within(table).getByText('qc.z(1)')).toBeInTheDocument();

    await expectNoAxeViolations(container);

    // Switch Base to v3 as well -> identical versions show no changes
    await user.selectOptions(baseSelect, 'v3');
    expect(screen.getByRole('status')).toHaveTextContent('No changes between these versions');
    expect(screen.getByText(/both selections contain identical qiskit code/i)).toBeInTheDocument();

    await expectNoAxeViolations(container);
  });
});
