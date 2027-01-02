import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { App } from '../App';
import { api } from '../api/client';
import { ExperimentRecord, Template } from '../types';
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
  await screen.findByRole('button', { name: /The Quantum Link/ });
  return view;
}

async function openTemplate(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('button', { name: /The Quantum Link/ }));
  return openCode(user);
}

/** People can only type into the editor once its section is open. */
async function openCode(user: ReturnType<typeof userEvent.setup>) {
  const toggle = await screen.findByRole('button', { name: 'See and edit the code' });
  if (toggle.getAttribute('aria-expanded') === 'false') await user.click(toggle);
  return screen.getByLabelText('Generated Qiskit Code');
}

async function generateFromPrompt(user: ReturnType<typeof userEvent.setup>) {
  const prompt = screen.getByLabelText(/describe your quantum experiment/i);
  if (!(prompt as HTMLTextAreaElement).value) await user.type(prompt, 'Make a Bell state');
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

    await waitFor(() => expect(api.createExperiment).toHaveBeenCalledTimes(2));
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

    await user.type(await openCode(user), ' edited');

    expect(screen.queryByText(/^Matched:/)).not.toBeInTheDocument();
  });

  it('shows no match for an experiment it cannot name', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    vi.mocked(api.createExperiment).mockResolvedValue(makeRecord('something-unknown'));

    await generateFromPrompt(user);

    await waitFor(() => expect(api.createExperiment).toHaveBeenCalledTimes(1));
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

  it('closes after a template is chosen and moves keyboard focus to the circuit', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    const toggle = screen.getByRole('button', { name: 'Show templates' });
    await user.click(toggle);

    await user.click(screen.getByRole('button', { name: /The Quantum Link/ }));

    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Circuit' })).toHaveFocus());
  });
});

const STALE_NOTICE = 'These results are from before your edit. Run again to update them.';

describe('Editing after a run', () => {
  it('marks the results as old and holds back the explanation and download', async () => {
    const user = userEvent.setup();
    const { container } = await renderLoadedApp();
    const editor = await openTemplate(user);
    vi.spyOn(api, 'executeExperiment').mockResolvedValue(makeCompleteRecord('quantum-link'));
    await user.click(screen.getByRole('button', { name: /run on local simulator/i }));
    await screen.findByRole('status', { name: 'Status: Complete' });
    const download = screen.getByRole('button', { name: /download jupyter notebook/i });
    expect(screen.getByText('Written for beginners.')).toBeInTheDocument();
    expect(download).toBeEnabled();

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
    await openTemplate(user);
    expect(screen.getByText('Written for beginners.')).toBeInTheDocument();

    await user.type(screen.getByLabelText('Generated Qiskit Code'), '!');

    expect(screen.queryByText('Written for beginners.')).not.toBeInTheDocument();
  });
});

describe('Opening the page', () => {
  it('invites a choice and saves nothing', async () => {
    const { container } = await renderLoadedApp();

    expect(screen.getByText('Choose a template or describe an experiment to begin.')).toBeInTheDocument();
    expect(api.createExperiment).not.toHaveBeenCalled();
    expect(screen.queryByLabelText('Generated Qiskit Code')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /run on local simulator/i })).not.toBeInTheDocument();
    await expectNoAxeViolations(container);
  });

  it('says when the local server cannot be reached', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {});
    vi.mocked(api.getTemplates).mockRejectedValue(new TypeError('Failed to fetch'));
    render(<App />);

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'QuantumUI could not reach its local server. Check that the backend is running, then reload this page.'
    );
    expect(screen.queryByText(/^Choose a template/)).not.toBeInTheDocument();
  });
});

describe('Code editor', () => {
  it('opens an experiment without React warnings', async () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {});
    const user = userEvent.setup();
    await renderLoadedApp();
    await openTemplate(user);

    expect(consoleError).not.toHaveBeenCalled();
  });

  it('can be emptied', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    const editor = await openTemplate(user);

    await user.clear(editor);

    expect(editor).toHaveValue('');
  });

  it('labels the code as edited only while it differs from the original', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    const editor = await openTemplate(user);
    const label = () => within(editor.closest('.panel') as HTMLElement).queryByText('Edited by You');

    await user.type(editor, '!');
    expect(label()).toBeInTheDocument();

    await user.type(editor, '{Backspace}');
    expect(label()).not.toBeInTheDocument();
  });

  it('is locked during a run so the response cannot overwrite typing', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    const editor = await openTemplate(user);
    let finish: (record: ExperimentRecord) => void = () => {};
    vi.spyOn(api, 'executeExperiment').mockReturnValue(new Promise((resolve) => { finish = resolve; }));

    await user.click(screen.getByRole('button', { name: /run on local simulator/i }));
    expect(editor).toHaveAttribute('readonly');

    finish(makeCompleteRecord('quantum-link'));
    await waitFor(() => expect(editor).not.toHaveAttribute('readonly'));
  });
});

describe('Requests and local changes', () => {
  it('runs the shot count on screen after validating', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await openTemplate(user);
    // The server still holds the shot count from the last run.
    vi.spyOn(api, 'validateCode').mockResolvedValue(makeRecord('quantum-link'));
    const execute = vi.spyOn(api, 'executeExperiment').mockResolvedValue(makeCompleteRecord('quantum-link'));
    const shots = screen.getByLabelText(/shots/i);

    await user.clear(shots);
    await user.type(shots, '500');
    await user.click(screen.getByRole('button', { name: /re-validate/i }));
    const run = screen.getByRole('button', { name: /run on local simulator/i });
    await waitFor(() => expect(run).not.toHaveAttribute('aria-disabled', 'true'));
    await user.click(run);

    expect(shots).toHaveDisplayValue('500');
    expect(execute.mock.calls[0][1]).toMatchObject({ shots: 500 });
  });

  it('ignores template clicks while a request is in progress', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await openTemplate(user);
    let finish: (record: ExperimentRecord) => void = () => {};
    vi.spyOn(api, 'executeExperiment').mockReturnValue(new Promise((resolve) => { finish = resolve; }));
    await user.click(screen.getByRole('button', { name: /run on local simulator/i }));

    const card = screen.getByRole('button', { name: /The Quantum Link/ });
    expect(card).toHaveAttribute('aria-disabled', 'true');
    await user.click(card);
    expect(api.createExperiment).toHaveBeenCalledTimes(1);

    finish(makeCompleteRecord('quantum-link'));
    await waitFor(() => expect(card).not.toHaveAttribute('aria-disabled', 'true'));
  });

  it('does not say a check passed when that code failed to run', async () => {
    const user = userEvent.setup();
    const report = {
      is_valid: true, syntax_passed: true, imports_passed: true, safety_passed: true, circuit_valid: true,
      errors: [], unauthorized_imports: [], blocked_keywords: [],
    };
    const record = makeCompleteRecord('quantum-link');
    vi.mocked(api.createExperiment).mockResolvedValue({
      ...record,
      validation_report: report,
      execution_result: { ...record.execution_result, status: 'Failed', raw_result: undefined, error_message: 'It failed.' },
    });
    await renderLoadedApp();
    await openTemplate(user);

    expect(screen.queryByText(/Validation Passed/)).not.toBeInTheDocument();
    expect(screen.getByText(/The check found no problems, but this code failed when it ran./)).toBeInTheDocument();
  });

  it('does not show an old check result beside an unchecked edit', async () => {
    const user = userEvent.setup();
    const report = {
      is_valid: true, syntax_passed: true, imports_passed: true, safety_passed: true, circuit_valid: true,
      errors: [], unauthorized_imports: [], blocked_keywords: [],
    };
    vi.mocked(api.createExperiment).mockResolvedValue(makeRecord('quantum-link', { validation_report: report }));
    await renderLoadedApp();
    const editor = await openTemplate(user);
    expect(screen.getByText(/Validation Passed/)).toBeInTheDocument();
    expect(screen.getByText(/No problems found. Run it to see results./)).toBeInTheDocument();

    await user.type(editor, 'import os');

    expect(screen.queryByText(/Validation Passed/)).not.toBeInTheDocument();
    expect(screen.getByText('Not checked since your edit. Validate or run it to check it.')).toBeInTheDocument();
  });
});

/** Makes an API call wait until the returned function is called. */
function holdRequest(method: 'createExperiment' | 'validateCode' | 'executeExperiment') {
  let finish: (record: ExperimentRecord) => void = () => {};
  const call = vi.spyOn(api, method).mockReturnValue(new Promise((resolve) => { finish = resolve; }));
  return { call, finish: (record: ExperimentRecord) => finish(record) };
}

describe('Progress and focus', () => {
  const runButton = () => screen.getByRole('button', { name: /run on local simulator/i });
  const heading = (name: string) => screen.getByRole('heading', { name });
  const badge = (status: string) => screen.findByRole('status', { name: `Status: ${status}` });

  it('shows Running (Simulator) during a run and the saved status afterwards', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await openTemplate(user);
    const run = holdRequest('executeExperiment');
    expect(await badge('Draft')).toBeInTheDocument();

    await user.click(runButton());
    expect(await badge('Running (Simulator)')).toBeInTheDocument();

    run.finish(makeCompleteRecord('quantum-link'));
    expect(await badge('Complete')).toBeInTheDocument();
  });

  it('shows Validating during a check', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await openTemplate(user);
    const check = holdRequest('validateCode');

    await user.click(screen.getByRole('button', { name: /re-validate/i }));
    expect(await badge('Validating')).toBeInTheDocument();

    check.finish(makeRecord('quantum-link'));
    expect(await badge('Draft')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /re-validate/i })).toHaveFocus();
  });

  it.each([
    ['Complete', makeCompleteRecord('quantum-link')],
    ['Failed', makeRecord('quantum-link', {
      execution_result: { backend_metadata: {}, status: 'Failed', error_message: 'It did not run.', timestamps: {} },
    })],
  ])('moves focus to the results when a run ends as %s', async (_status, record) => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await openTemplate(user);
    vi.spyOn(api, 'executeExperiment').mockResolvedValue(record);

    await user.click(runButton());

    await waitFor(() => expect(heading('Results')).toHaveFocus());
  });

  it('keeps focus on Run when the request is refused', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await openTemplate(user);
    vi.spyOn(api, 'executeExperiment').mockRejectedValue(new Error('The server stopped.'));

    await user.click(runButton());

    expect(await screen.findByRole('alert')).toHaveTextContent('The server stopped.');
    expect(runButton()).toHaveFocus();
  });

  const chooseCard = (user: ReturnType<typeof userEvent.setup>) =>
    user.click(screen.getByRole('button', { name: /The Quantum Link/ }));

  it.each([['a template', chooseCard], ['a prompt', generateFromPrompt]])(
    'moves focus to the circuit when %s opens an experiment',
    async (_source, open) => {
      const user = userEvent.setup();
      await renderLoadedApp();

      await open(user);

      await waitFor(() => expect(heading('Circuit')).toHaveFocus());
    }
  );

  it('keeps focus on Generate when a prompt is refused', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    vi.mocked(api.createExperiment).mockRejectedValue(new Error('could not match your prompt'));

    await generateFromPrompt(user);

    await screen.findByRole('alert');
    expect(screen.getByRole('button', { name: /generate circuit/i })).toHaveFocus();
  });

  it('runs once when Run is pressed twice', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await openTemplate(user);
    const run = holdRequest('executeExperiment');

    await user.dblClick(runButton());

    expect(run.call).toHaveBeenCalledTimes(1);
    expect(runButton()).toHaveAttribute('aria-disabled', 'true');
    run.finish(makeCompleteRecord('quantum-link'));
    await badge('Complete');
  });

  it('names the action in progress', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    const inStatus = (text: string) => screen.getAllByRole('status').some((region) => region.textContent === text);

    const open = holdRequest('createExperiment');
    await user.click(screen.getByRole('button', { name: /The Quantum Link/ }));
    expect(inStatus('Opening the experiment...')).toBe(true);
    open.finish(makeRecord('quantum-link'));
    await waitFor(() => expect(inStatus('Opening the experiment...')).toBe(false));

    const generate = holdRequest('createExperiment');
    await generateFromPrompt(user);
    expect(inStatus('Turning your idea into a quantum circuit...')).toBe(true);
    generate.finish(makeRecord('quantum-link'));
    await waitFor(() => expect(inStatus('Turning your idea into a quantum circuit...')).toBe(false));

    const run = holdRequest('executeExperiment');
    await user.click(runButton());
    expect(screen.queryByText(/Turning your idea|Opening the experiment/)).not.toBeInTheDocument();
    run.finish(makeCompleteRecord('quantum-link'));
    await badge('Complete');
  });
});

/** Checks that elements appear in this order on the page. */
function expectInOrder(...elements: HTMLElement[]) {
  for (let i = 1; i < elements.length; i += 1) {
    expect(elements[i - 1].compareDocumentPosition(elements[i]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  }
}

describe('Page order', () => {
  const heading = (name: string) => screen.getByRole('heading', { name });

  it('welcomes a new visitor until an experiment is open', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    expect(heading('Welcome to QuantumUI')).toBeInTheDocument();

    vi.mocked(api.createExperiment).mockRejectedValueOnce(new Error('could not match your prompt'));
    await generateFromPrompt(user);
    await screen.findByRole('alert');
    expect(heading('Welcome to QuantumUI')).toBeInTheDocument();

    await openTemplate(user);
    expect(screen.queryByRole('heading', { name: 'Welcome to QuantumUI' })).not.toBeInTheDocument();
  });

  it('puts what to expect and Run between the circuit and the results', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await openTemplate(user);

    expectInOrder(
      heading('Circuit'),
      heading('What to expect'),
      screen.getByRole('button', { name: /run on local simulator/i }),
      heading('Results')
    );
  });

  it('explains the result under it after a run', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await openTemplate(user);
    vi.spyOn(api, 'executeExperiment').mockResolvedValue(makeCompleteRecord('quantum-link'));

    await user.click(screen.getByRole('button', { name: /run on local simulator/i }));

    expectInOrder(heading('Results'), await screen.findByRole('heading', { name: 'What this means' }));
    expect(screen.queryByRole('heading', { name: 'What to expect' })).not.toBeInTheDocument();
  });

  it('keeps the chosen explanation level after a run', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await openTemplate(user);
    vi.spyOn(api, 'executeExperiment').mockResolvedValue(makeCompleteRecord('quantum-link'));
    await user.click(screen.getByRole('button', { name: 'technical' }));

    await user.click(screen.getByRole('button', { name: /run on local simulator/i }));

    await screen.findByRole('heading', { name: 'What this means' });
    expect(screen.getByText('Written for experts.')).toBeInTheDocument();
  });
});

describe('Code section', () => {
  const runCode = () => screen.getByRole('button', { name: 'Run this code' });

  it('keeps the code closed until it is asked for, for each experiment', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    const card = screen.getByRole('button', { name: /The Quantum Link/ });
    await user.click(card);
    expect(await screen.findByLabelText('Generated Qiskit Code')).not.toBeVisible();

    await openCode(user);
    expect(screen.getByLabelText('Generated Qiskit Code')).toBeVisible();

    vi.mocked(api.createExperiment).mockResolvedValue(makeRecord('quantum-link', { experiment_id: 'another' }));
    await user.click(card);
    await waitFor(() => expect(screen.getByLabelText('Generated Qiskit Code')).not.toBeVisible());
  });

  it('keeps an edit when the code is closed and opened again', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await user.type(await openTemplate(user), '!');
    const toggle = screen.getByRole('button', { name: 'See and edit the code' });

    await user.click(toggle);
    await user.click(toggle);

    expect(screen.getByLabelText('Generated Qiskit Code')).toHaveValue('generated code!');
  });

  it('runs the edited code from the code section', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    const editor = await openTemplate(user);
    const execute = vi.spyOn(api, 'executeExperiment').mockResolvedValue(makeCompleteRecord('quantum-link'));
    const shots = screen.getByLabelText(/shots/i);
    await user.clear(shots);
    await user.type(shots, '300');
    await user.type(editor, '!');

    await user.click(runCode());

    expect(execute).toHaveBeenCalledWith('exp-quantum-link', expect.objectContaining({ shots: 300 }), 'generated code!');
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Results' })).toHaveFocus());
  });

  it('does not run from the code section while the shot count is invalid', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await openTemplate(user);
    const execute = vi.spyOn(api, 'executeExperiment').mockResolvedValue(makeCompleteRecord('quantum-link'));
    const shots = screen.getByLabelText(/shots/i);

    await user.clear(shots);
    await user.click(runCode());

    expect(execute).not.toHaveBeenCalled();
    expect(runCode()).toHaveAttribute('aria-disabled', 'true');
    expect(runCode()).toHaveAccessibleDescription('Enter a valid shot count above to run.');

    await user.type(shots, '5');
    await user.click(runCode());
    expect(execute).toHaveBeenCalledTimes(1);
  });

  it('forgets an invalid shot count when another experiment opens', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await openTemplate(user);
    await user.clear(screen.getByLabelText(/shots/i));
    vi.mocked(api.createExperiment).mockResolvedValue(makeRecord('quantum-link', { experiment_id: 'another' }));

    await user.click(screen.getByRole('button', { name: /The Quantum Link/ }));

    await waitFor(() => expect(screen.getByLabelText(/shots/i)).toHaveDisplayValue('1024'));
    await openCode(user);
    expect(runCode()).toHaveAttribute('aria-disabled', 'false');
  });

  it('places the code after the results and before the comparison', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await openTemplate(user);

    expectInOrder(
      screen.getByRole('heading', { name: 'Results' }),
      screen.getByRole('button', { name: 'See and edit the code' }),
      screen.getByRole('heading', { name: /Code Diff/ }),
      screen.getByRole('heading', { name: 'Side-by-Side Result Comparison' })
    );
  });
});

describe('Try changing something', () => {
  const panel = () => screen.queryByRole('region', { name: 'Try changing something' });
  const withSuggestions = { ...bellTemplate, suggestion_chips: ['Entangle three qubits', 'Make a noisy Bell state'] };

  async function runIt(user: ReturnType<typeof userEvent.setup>, record = makeCompleteRecord('quantum-link')) {
    vi.spyOn(api, 'executeExperiment').mockResolvedValue(record);
    await user.click(screen.getByRole('button', { name: /run on local simulator/i }));
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Results' })).toHaveFocus());
  }

  beforeEach(() => {
    vi.mocked(api.getTemplates).mockResolvedValue([withSuggestions]);
  });

  it('offers changes only after a current, finished run', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    const editor = await openTemplate(user);
    expect(panel()).not.toBeInTheDocument();

    await runIt(user);
    expect(panel()).toBeInTheDocument();
    expectInOrder(screen.getByRole('heading', { name: 'What this means' }), panel() as HTMLElement, editor);

    await user.type(editor, '!');
    expect(panel()).not.toBeInTheDocument();
  });

  it('offers nothing after a failed run', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await openTemplate(user);

    await runIt(user, makeRecord('quantum-link', {
      execution_result: { backend_metadata: {}, status: 'Failed', error_message: 'It did not run.', timestamps: {} },
    }));

    expect(panel()).not.toBeInTheDocument();
  });

  it('opens a suggestion straight away', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await openTemplate(user);
    await runIt(user);
    vi.mocked(api.createExperiment).mockResolvedValue(makeRecord('ghz-3qubit'));

    await user.click(within(panel() as HTMLElement).getByRole('button', { name: 'Entangle three qubits' }));

    await waitFor(() => expect(screen.getByRole('heading', { name: 'Circuit' })).toHaveFocus());
    expect(api.createExperiment).toHaveBeenLastCalledWith({ prompt_text: 'Entangle three qubits' });
    expect(screen.getByLabelText(/describe your quantum experiment/i)).toHaveValue('Entangle three qubits');
    expect(screen.getByText('Matched: GHZ State (3 qubits)')).toBeInTheDocument();
  });

  it("offers the template's suggestions for an experiment made from a prompt", async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await generateFromPrompt(user);
    await screen.findByText(/^Matched:/);

    await runIt(user);

    expect(within(panel() as HTMLElement).getByRole('button', { name: 'Make a noisy Bell state' })).toBeInTheDocument();
  });

  it('offers only the shot count when there are no suggestions', async () => {
    const user = userEvent.setup();
    vi.mocked(api.createExperiment).mockResolvedValue(makeRecord('ghz-3qubit'));
    await renderLoadedApp();
    await generateFromPrompt(user);
    await screen.findByText(/^Matched:/);

    await runIt(user, makeCompleteRecord('ghz-3qubit'));

    const buttons = within(panel() as HTMLElement).getAllByRole('button');
    expect(buttons.map((button) => button.textContent)).toEqual(['Change the number of shots']);
  });

  it('goes to the Shots box', async () => {
    const user = userEvent.setup();
    await renderLoadedApp();
    await openTemplate(user);
    await runIt(user);

    await user.click(screen.getByRole('button', { name: 'Change the number of shots' }));

    expect(screen.getByLabelText(/^shots/i)).toHaveFocus();
  });
});

describe('Error messages', () => {
  const unreachable = 'QuantumUI could not reach its local server. Check that the backend is running, then try again.';

  it('says in plain English that a run could not reach the server', async () => {
    vi.spyOn(api, 'executeExperiment').mockRejectedValue(new TypeError('Failed to fetch'));
    const user = userEvent.setup();
    await renderLoadedApp();
    await openTemplate(user);

    await user.click(screen.getByRole('button', { name: 'Run on local simulator' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(unreachable);
    expect(screen.queryByText(/failed to fetch/i)).not.toBeInTheDocument();
  });

  it('removes an old error once the code is checked', async () => {
    vi.spyOn(api, 'executeExperiment').mockRejectedValue(new TypeError('Failed to fetch'));
    vi.spyOn(api, 'validateCode').mockResolvedValue(makeRecord('quantum-link'));
    const user = userEvent.setup();
    await renderLoadedApp();
    const editor = await openTemplate(user);
    await user.click(screen.getByRole('button', { name: 'Run on local simulator' }));
    await screen.findByRole('alert');

    await user.type(editor, ' # note');
    await user.click(screen.getByRole('button', { name: /validate/i }));

    await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument());
  });
});
