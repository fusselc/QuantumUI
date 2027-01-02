import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ExecutionControlBar } from '../ExecutionControlBar';
import { SharingPanel } from '../SharingPanel';
import { ExecutionConfig } from '../../types';
import { expectNoAxeViolations } from '../../test/axe';

const simulatorConfig: ExecutionConfig = {
  primitive_type: 'Sampler',
  backend_id: 'aer_simulator',
  shots: 1024,
  mode: 'job',
  transpiler_settings: {
    optimization_level: 1,
  },
};

describe('ExecutionControlBar (local-only scaffolding)', () => {
  it('stays locked to the local Qiskit Aer simulator without hardware controls', () => {
    const onConfigChange = vi.fn();

    render(
      <ExecutionControlBar
        config={simulatorConfig}
        onConfigChange={onConfigChange}
        onShotsValidChange={vi.fn()}
        onExecute={vi.fn()}
        activity="idle"
      />
    );

    expect(screen.getByText(/local qiskit aer simulator/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /run on local simulator/i })).toBeEnabled();
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument();
    expect(screen.queryByText(/physical qpu|hardware|ibm/i)).not.toBeInTheDocument();

    const shotsInput = screen.getByLabelText(/shots/i);
    fireEvent.change(shotsInput, { target: { value: '2048' } });
    expect(onConfigChange).toHaveBeenCalledWith(
      expect.objectContaining({
        shots: 2048,
        backend_id: 'aer_simulator',
      })
    );
  });

  it('has no axe accessibility violations', async () => {
    const { container } = render(
      <ExecutionControlBar
        config={simulatorConfig}
        onConfigChange={vi.fn()}
        onShotsValidChange={vi.fn()}
        onExecute={vi.fn()}
        activity="idle"
      />
    );

    await expectNoAxeViolations(container);
  });
});

describe('Shots box', () => {
  function renderShots() {
    const onConfigChange = vi.fn();
    const view = render(
      <ExecutionControlBar config={simulatorConfig} onConfigChange={onConfigChange} onShotsValidChange={vi.fn()} onExecute={vi.fn()} activity="idle" />
    );
    return { ...view, onConfigChange, box: screen.getByLabelText(/shots/i) };
  }

  it('keeps what was typed after being cleared', async () => {
    const user = userEvent.setup();
    const { box, onConfigChange } = renderShots();

    await user.clear(box);
    await user.type(box, '500');

    expect(box).toHaveDisplayValue('500');
    expect(onConfigChange).toHaveBeenLastCalledWith(expect.objectContaining({ shots: 500 }));
    expect(screen.getByRole('button', { name: /run on local simulator/i })).toBeEnabled();
  });

  it.each(['', '0', '100001', '1.5', '-5'])('explains that "%s" cannot be used and stops the run', async (value) => {
    const { container, box, onConfigChange } = renderShots();

    fireEvent.change(box, { target: { value } });

    expect(box).toHaveAccessibleDescription('Enter a whole number from 1 to 100,000.');
    expect(box).toBeInvalid();
    expect(screen.getByRole('button', { name: /run on local simulator/i })).toBeDisabled();
    expect(onConfigChange).not.toHaveBeenCalled();
    await expectNoAxeViolations(container);
  });
});

describe('SharingPanel (local-only scaffolding)', () => {
  it('offers private notebook download only and no public sharing or Colab launch controls', async () => {
    const user = userEvent.setup();
    const onExportNotebook = vi.fn();

    render(<SharingPanel onExportNotebook={onExportNotebook} />);

    expect(screen.getByText(/private notebook/i)).toBeInTheDocument();
    expect(screen.getByText(/stays on this machine/i)).toBeInTheDocument();
    expect(screen.getByText(/this version does not publish experiments/i)).toBeInTheDocument();

    expect(screen.queryAllByRole('checkbox')).toHaveLength(0);
    expect(screen.queryAllByRole('switch')).toHaveLength(0);
    expect(screen.queryByRole('button', { name: /colab|publish|dataset|social/i })).not.toBeInTheDocument();

    const downloadButton = screen.getByRole('button', { name: /download jupyter notebook/i });
    await user.click(downloadButton);
    expect(onExportNotebook).toHaveBeenCalledTimes(1);
  });

  it('explains why an unchecked edit cannot be downloaded yet', async () => {
    const { container } = render(<SharingPanel onExportNotebook={vi.fn()} hasUncheckedEdit />);

    const download = screen.getByRole('button', { name: /download jupyter notebook/i });
    expect(download).toBeDisabled();
    expect(download).toHaveAccessibleDescription('Validate or run your edit to include it.');
    await expectNoAxeViolations(container);
  });

  it('has no axe accessibility violations', async () => {
    const { container } = render(<SharingPanel onExportNotebook={vi.fn()} />);

    await expectNoAxeViolations(container);
  });
});
