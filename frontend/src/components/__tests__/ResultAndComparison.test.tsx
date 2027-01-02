import { describe, it, expect } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ResultPanel } from '../ResultPanel';
import { ResultComparisonPanel, ComparisonRunOption } from '../ResultComparisonPanel';
import { ExecutionResult, ExplanationByLevel } from '../../types';
import { expectNoAxeViolations } from '../../test/axe';

const sampleExplanation: ExplanationByLevel = {
  beginner: 'Beginner explanation of simulated counts.',
  intermediate: 'Intermediate amplitude and channel explanation.',
  technical: 'Technical Kraus operator and density matrix explanation.',
};

const idealResult: ExecutionResult = {
  raw_result: { '00': 500, '11': 500 },
  backend_metadata: {
    simulator: 'aer_simulator',
    noise_enabled: false,
    seed_simulator: 42,
    transpiled_depth: 3,
  },
  noise_metadata: {
    enabled: false,
    noise_instructions: [],
    noise_qubits: [],
    basis_gates: [],
    summary: 'Ideal noiseless local Aer simulation.',
  },
  status: 'Complete',
  execution_time_ms: 12.4,
  timestamps: { completed_at: '2026-12-03T22:40:00Z' },
};

const noisyResult: ExecutionResult = {
  raw_result: { '00': 440, '01': 55, '10': 65, '11': 440 },
  backend_metadata: {
    simulator: 'aer_simulator',
    noise_enabled: true,
    seed_simulator: 42,
    transpiled_depth: 3,
  },
  noise_metadata: {
    enabled: true,
    noise_instructions: ['cx', 'h'],
    noise_qubits: [],
    basis_gates: ['cx', 'id', 'rz', 'sx'],
    summary: 'Local Aer NoiseModel active on instructions: cx, h.',
  },
  status: 'Complete',
  execution_time_ms: 18.7,
  timestamps: { completed_at: '2026-12-03T22:41:00Z' },
};

const comparisonRuns: ComparisonRunOption[] = [
  {
    id: 'exp-1:run-1',
    label: 'Bell State — Run #1 (v1, Ideal, 1000 shots)',
    experimentPrompt: 'Create an entangled Bell state.',
    runNumber: 1,
    codeVersion: 1,
    author: 'ai',
    shots: 1000,
    seedSimulator: 42,
    isNoisy: false,
    noiseSummary: 'Ideal noiseless local Aer simulation.',
    noiseInstructions: [],
    transpiledDepth: 3,
    rawResult: { '00': 500, '11': 500 },
    completedAt: '2026-12-03T22:40:00Z',
  },
  {
    id: 'exp-1:run-2',
    label: 'Bell State — Run #2 (v2, Noisy, 1000 shots)',
    experimentPrompt: 'Create a noisy Bell state with depolarizing error.',
    runNumber: 2,
    codeVersion: 2,
    author: 'user',
    shots: 1000,
    seedSimulator: 42,
    isNoisy: true,
    noiseSummary: 'Local Aer NoiseModel active on instructions: cx, h.',
    noiseInstructions: ['cx', 'h'],
    transpiledDepth: 3,
    rawResult: { '00': 440, '01': 55, '10': 65, '11': 440 },
    completedAt: '2026-12-03T22:41:00Z',
  },
  {
    id: 'exp-1:run-3',
    label: 'Bell State — Run #3 (v3, Noisy, 1000 shots)',
    experimentPrompt: 'Higher depolarizing error on Bell state.',
    runNumber: 3,
    codeVersion: 3,
    author: 'user',
    shots: 1000,
    seedSimulator: 99,
    isNoisy: true,
    noiseSummary: 'Local Aer NoiseModel active on instructions: cx, h, measure.',
    noiseInstructions: ['cx', 'h', 'measure'],
    transpiledDepth: 4,
    rawResult: { '00': 400, '01': 100, '10': 100, '11': 400 },
    completedAt: '2026-12-03T22:42:00Z',
  },
];

describe('ResultPanel noise telemetry and accessibility', () => {
  it('renders noisy simulator badge, channels, seed, depth, and explanation levels with no axe violations', async () => {
    const user = userEvent.setup();
    const { container } = render(<ResultPanel result={noisyResult} explanation={sampleExplanation} />);

    expect(screen.getByText(/noisy local simulator \(noisemodel\)/i)).toBeInTheDocument();
    expect(screen.getByText(/local aer noisemodel active on instructions: cx, h/i)).toBeInTheDocument();
    expect(screen.getByText(/active noise channels: cx, h/i)).toBeInTheDocument();
    expect(screen.getByText(/seed: 42/i)).toBeInTheDocument();
    expect(screen.getByText(/transpiled depth: 3/i)).toBeInTheDocument();

    expect(screen.getByText(sampleExplanation.beginner)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /technical/i }));
    expect(screen.getByText(sampleExplanation.technical)).toBeInTheDocument();

    await expectNoAxeViolations(container);
  });

  it('renders ideal simulator badge and passes axe checks', async () => {
    const { container } = render(<ResultPanel result={idealResult} explanation={sampleExplanation} />);

    expect(screen.getByText(/ideal local simulator \(noiseless\)/i)).toBeInTheDocument();
    expect(screen.queryByText(/active noise channels/i)).not.toBeInTheDocument();

    await expectNoAxeViolations(container);
  });
});

describe('ResultPanel before, after and since a run', () => {
  const staleNotice = 'These results are from before your edit. Run again to update them.';
  const failed: ExecutionResult = {
    backend_metadata: {},
    status: 'Failed',
    error_message: 'This circuit did not pass checks.',
    timestamps: {},
  };

  it('shows what to expect before a run, at each level', async () => {
    const user = userEvent.setup();
    const { container } = render(<ResultPanel explanation={sampleExplanation} />);

    expect(screen.getByText('What to expect')).toBeInTheDocument();
    expect(screen.getByText(sampleExplanation.beginner)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /intermediate/i }));
    expect(screen.getByText(sampleExplanation.intermediate)).toBeInTheDocument();
    await expectNoAxeViolations(container);
  });

  it('explains a finished run without crediting an AI', () => {
    render(<ResultPanel result={idealResult} explanation={sampleExplanation} />);

    expect(screen.getByText('What this means')).toBeInTheDocument();
    expect(screen.queryByText('What to expect')).not.toBeInTheDocument();
    expect(screen.queryByText(/AI Explanation/)).not.toBeInTheDocument();
  });

  it('announces that results are old in a region that was already on the page', async () => {
    const { container, rerender } = render(<ResultPanel result={idealResult} explanation={sampleExplanation} />);
    const region = screen.getByRole('status');
    expect(region).toBeEmptyDOMElement();

    rerender(<ResultPanel result={idealResult} isStale />);

    expect(region).toHaveTextContent(staleNotice);
    expect(screen.getAllByText('500 shots (50.0%)')).toHaveLength(2);
    expect(screen.queryByText('What this means')).not.toBeInTheDocument();
    await expectNoAxeViolations(container);
  });

  it('drops a failure message that belongs to older code', () => {
    const { rerender } = render(<ResultPanel result={failed} />);
    expect(screen.getByRole('alert')).toHaveTextContent('did not pass checks');

    rerender(<ResultPanel result={failed} explanation={sampleExplanation} isStale />);

    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.queryByText(staleNotice)).not.toBeInTheDocument();
    expect(screen.getByText('What to expect')).toBeInTheDocument();
  });
});

describe('ResultComparisonPanel', () => {
  it('shows guidance when fewer than two runs exist and passes axe checks', async () => {
    const { container } = render(<ResultComparisonPanel runs={[comparisonRuns[0]]} />);

    expect(screen.getByText(/complete at least two local simulator runs/i)).toBeInTheDocument();
    expect(screen.queryByRole('table')).not.toBeInTheDocument();

    await expectNoAxeViolations(container);
  });

  it('compares two selected runs with aligned bitstrings, deltas, metadata headers, and zero axe violations', async () => {
    const user = userEvent.setup();
    const { container } = render(<ResultComparisonPanel runs={comparisonRuns} />);

    // Defaults to Run #2 (Run A) vs Run #3 (Run B)
    const selectA = screen.getByLabelText(/run a \(baseline\)/i);
    const selectB = screen.getByLabelText(/run b \(comparison\)/i);
    expect(selectA).toHaveValue('exp-1:run-2');
    expect(selectB).toHaveValue('exp-1:run-3');

    // Switch Run A to Ideal Run #1 and Run B to Noisy Run #2
    await user.selectOptions(selectA, 'exp-1:run-1');
    await user.selectOptions(selectB, 'exp-1:run-2');

    expect(screen.getByText(/ideal simulator/i)).toBeInTheDocument();
    expect(screen.getByText(/noisy simulator/i)).toBeInTheDocument();
    expect(screen.getAllByText(/transpiled depth: 3/i)).toHaveLength(2);

    const table = screen.getByRole('table', {
      name: /side-by-side bitstring outcome comparison between run a and run b/i,
    });
    const rows = within(table).getAllByRole('row');
    // 1 header row + 4 aligned bitstring rows (00, 01, 10, 11)
    expect(rows).toHaveLength(5);

    // Check |00> row: 500 (50.0%) -> 440 (44.0%), delta -6.0% ↓
    expect(rows[1]).toHaveTextContent('|00⟩');
    expect(rows[1]).toHaveTextContent('500 (50.0%)');
    expect(rows[1]).toHaveTextContent('440 (44.0%)');
    expect(rows[1]).toHaveTextContent('-6.0% ↓');

    // Check |01> row: 0 (0.0%) -> 55 (5.5%), delta +5.5% ↑
    expect(rows[2]).toHaveTextContent('|01⟩');
    expect(rows[2]).toHaveTextContent('0 (0.0%)');
    expect(rows[2]).toHaveTextContent('55 (5.5%)');
    expect(rows[2]).toHaveTextContent('+5.5% ↑');

    // Check |10> row: 0 (0.0%) -> 65 (6.5%), delta +6.5% ↑
    expect(rows[3]).toHaveTextContent('|10⟩');
    expect(rows[3]).toHaveTextContent('+6.5% ↑');

    // Check |11> row: 500 (50.0%) -> 440 (44.0%), delta -6.0% ↓
    expect(rows[4]).toHaveTextContent('|11⟩');
    expect(rows[4]).toHaveTextContent('-6.0% ↓');

    await expectNoAxeViolations(container);
  });
});
