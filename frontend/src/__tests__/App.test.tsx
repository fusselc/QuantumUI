import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { App } from '../App';
import { api } from '../api/client';
import { Template } from '../types';
import { expectNoAxeViolations } from '../test/axe';
import { makeCompleteRecord, makeRecord } from '../test/records';

const explanation = { beginner: 'b', intermediate: 'i', technical: 't' };

const bellTemplate: Template = {
  template_id: 'quantum-link',
  name: 'The Quantum Link (Bell State)',
  description: 'Entangles two qubits.',
  difficulty: 'beginner',
  category: 'Foundations',
  prompt_text: 'Create a Bell state.',
  suggestion_chips: [],
  qiskit_code: 'bell code',
  circuit_description: 'Bell circuit.',
  explanation_by_level: explanation,
};

async function renderLoadedApp() {
  const view = render(<App />);
  // The first template opens on load; wait until that finishes.
  await waitFor(() => expect(screen.getByRole('button', { name: /generate circuit/i })).toBeEnabled());
  return view;
}

async function generateFromPrompt(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('button', { name: /generate circuit/i }));
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, 'getTemplates').mockResolvedValue([bellTemplate]);
  vi.spyOn(api, 'listExperiments').mockResolvedValue([]);
  vi.spyOn(api, 'createExperiment').mockResolvedValue(makeRecord('quantum-link'));
});

describe('Matched experiment label', () => {
  it.each([
    ['quantum-link', 'Matched: The Quantum Link (Bell State)'],
    ['ghz-3qubit', 'Matched: GHZ State (3 qubits)'],
  ])('announces the match for %s in a status region that was already on the page', async (id, label) => {
    const user = userEvent.setup();
    const { container } = await renderLoadedApp();
    const regions = screen.getAllByRole('status');
    vi.mocked(api.createExperiment).mockResolvedValue(makeRecord(id));

    await generateFromPrompt(user);

    const text = await screen.findByText(label);
    // Screen readers only announce reliably when the region existed before its text changed.
    expect(regions).toContain(text.closest('[role="status"]'));
    await expectNoAxeViolations(container);
  });

  it('shows no match when a template card opened the circuit', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    expect(screen.queryByText(/^Matched:/)).not.toBeInTheDocument();

    await generateFromPrompt(user);
    await screen.findByText(/^Matched:/);
    await user.click(screen.getByRole('button', { name: /The Quantum Link/ }));

    await waitFor(() => expect(api.createExperiment).toHaveBeenCalledTimes(3));
    expect(screen.queryByText(/^Matched:/)).not.toBeInTheDocument();
  });

  it('clears the match when the next prompt is refused', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await generateFromPrompt(user);
    await screen.findByText(/^Matched:/);

    vi.mocked(api.createExperiment).mockRejectedValue(new Error('could not match your prompt'));
    await generateFromPrompt(user);

    await screen.findByText('could not match your prompt');
    expect(screen.queryByText(/^Matched:/)).not.toBeInTheDocument();
  });

  it('hides the match once the code is edited', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await generateFromPrompt(user);
    await screen.findByText(/^Matched:/);

    await user.type(screen.getByDisplayValue('generated code'), ' edited');

    expect(screen.queryByText(/^Matched:/)).not.toBeInTheDocument();
  });

  it('shows no match for an experiment it cannot name', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    vi.mocked(api.createExperiment).mockResolvedValue(makeRecord('something-unknown'));

    await generateFromPrompt(user);

    await waitFor(() => expect(api.createExperiment).toHaveBeenCalledTimes(2));
    expect(screen.queryByText(/^Matched:/)).not.toBeInTheDocument();
  });
});

describe('Refused prompt', () => {
  it('announces the reason to screen readers', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    vi.mocked(api.createExperiment).mockRejectedValue(new Error('could not match your prompt'));

    await generateFromPrompt(user);

    expect(await screen.findByRole('alert')).toHaveTextContent('could not match your prompt');
  });
});

describe('Template list on small screens', () => {
  it('starts closed and opens from a labelled button', async () => {
    const user = userEvent.setup();
    const { container } = await renderLoadedApp();
    const toggle = screen.getByRole('button', { name: 'Show templates' });
    const list = container.querySelector(`#${toggle.getAttribute('aria-controls')}`);

    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(list).toHaveClass('template-list-closed');

    await user.click(toggle);

    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(toggle).toHaveAccessibleName('Hide templates');
    expect(list).not.toHaveClass('template-list-closed');
  });

  it('closes after a template is chosen and keeps keyboard focus on the button', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    const toggle = screen.getByRole('button', { name: 'Show templates' });
    await user.click(toggle);

    await user.click(screen.getByRole('button', { name: /The Quantum Link/ }));

    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(toggle).toHaveFocus();
  });
});

const STALE_NOTICE = 'These results are from before your edit. Run again to update them.';

describe('Editing after a run', () => {
  it('marks the results as old and holds back the explanation and download', async () => {
    const user = userEvent.setup();
    const { container } = await renderLoadedApp();
    vi.spyOn(api, 'executeExperiment').mockResolvedValue(makeCompleteRecord('quantum-link'));
    await user.click(screen.getByRole('button', { name: /run on local simulator/i }));
    await screen.findByRole('status', { name: 'Status: Complete' });
    const download = screen.getByRole('button', { name: /download jupyter notebook/i });
    expect(screen.getByText('Written for beginners.')).toBeInTheDocument();
    expect(download).toBeEnabled();

    const editor = screen.getByLabelText('Generated Qiskit Code');
    await user.type(editor, '!');

    expect(screen.getByRole('status', { name: 'Status: Draft' })).toBeInTheDocument();
    expect(screen.getByText(STALE_NOTICE)).toBeInTheDocument();
    expect(screen.getByText('600 shots (58.6%)')).toBeInTheDocument();
    expect(screen.queryByText('Written for beginners.')).not.toBeInTheDocument();
    expect(download).toBeDisabled();
    await expectNoAxeViolations(container);

    await user.type(editor, '{Backspace}');

    expect(screen.getByRole('status', { name: 'Status: Complete' })).toBeInTheDocument();
    expect(screen.queryByText(STALE_NOTICE)).not.toBeInTheDocument();
    expect(screen.getByText('Written for beginners.')).toBeInTheDocument();
    expect(download).toBeEnabled();
  });

  it('does not describe an unchecked edit with the old explanation before a run', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    expect(screen.getByText('Written for beginners.')).toBeInTheDocument();

    await user.type(screen.getByLabelText('Generated Qiskit Code'), '!');

    expect(screen.queryByText('Written for beginners.')).not.toBeInTheDocument();
  });
});
