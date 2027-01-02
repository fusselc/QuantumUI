import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ExplanationPanel } from '../ExplanationPanel';
import { ExecutionControlBar } from '../ExecutionControlBar';
import { expectNoAxeViolations } from '../../test/axe';
import { makeRecord } from '../../test/records';

const explanation = {
  beginner: 'A qubit in superposition is a mix. Each qubit gives one answer.',
  intermediate: 'The qubit enters a superposition.',
  technical: 'H maps the qubit to a superposition.',
};
const term = (name: string) => screen.getByRole('button', { name });
const QUBIT = /^The quantum version of a bit/;
const SUPERPOSITION = /^A combination of 0 and 1/;

describe('Definitions in an explanation', () => {
  it.each([
    ['Close', '{Tab}', '{Enter}'],
    ['Escape', '', '{Escape}'],
  ])('opens a definition and closes it with %s, returning focus to the term', async (_how, move, press) => {
    const user = userEvent.setup();
    const { container } = render(<ExplanationPanel title="What to expect" explanation={explanation} />);
    expect(term('superposition')).toHaveAttribute('aria-expanded', 'false');

    await user.click(term('superposition'));
    expect(term('superposition')).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText(SUPERPOSITION)).toBeVisible();
    await expectNoAxeViolations(container);

    if (move) await user.keyboard(move);
    await user.keyboard(press);
    expect(screen.queryByText(SUPERPOSITION)).not.toBeInTheDocument();
    expect(term('superposition')).toHaveFocus();
  });

  it('shows one definition at a time and closes it from its own term', async () => {
    const user = userEvent.setup();
    render(<ExplanationPanel title="What to expect" explanation={explanation} />);

    await user.click(term('superposition'));
    await user.click(term('qubit'));
    expect(screen.getByText(QUBIT)).toBeVisible();
    expect(screen.queryByText(SUPERPOSITION)).not.toBeInTheDocument();

    await user.click(term('qubit'));
    expect(screen.queryByText(QUBIT)).not.toBeInTheDocument();
  });

  it('defines terms only at the beginner level, and closes them when the level or text changes', async () => {
    const user = userEvent.setup();
    const { rerender } = render(<ExplanationPanel title="What to expect" explanation={explanation} />);
    await user.click(term('qubit'));
    await user.click(term('technical'));
    expect(screen.queryByRole('button', { name: 'qubit' })).not.toBeInTheDocument();
    expect(screen.queryByText(QUBIT)).not.toBeInTheDocument();
    expect(screen.getByText(explanation.technical)).toBeInTheDocument();

    await user.click(term('beginner'));
    await user.click(term('qubit'));
    rerender(<ExplanationPanel title="What to expect" explanation={{ ...explanation, beginner: 'Another qubit.' }} />);
    expect(screen.queryByText(QUBIT)).not.toBeInTheDocument();
  });
});

describe('Definition beside the Shots box', () => {
  it('explains shots', async () => {
    const user = userEvent.setup();
    const { container } = render(
      <ExecutionControlBar
        config={makeRecord('quantum-link').execution_config}
        onConfigChange={vi.fn()}
        onShotsValidChange={vi.fn()}
        onExecute={vi.fn()}
        activity="idle"
      />
    );

    await user.click(term('What are shots?'));

    expect(screen.getByText(/^How many times the circuit is run and measured/)).toBeVisible();
    await expectNoAxeViolations(container);
    await user.keyboard('{Escape}');
    expect(term('What are shots?')).toHaveFocus();
    expect(screen.queryByText(/^How many times/)).not.toBeInTheDocument();
  });
});

describe('The noise definition', () => {
  it('does not claim noise was added when an ideal run says there was none', async () => {
    const user = userEvent.setup();
    const ideal = 'This was an ideal simulation, so the counts include no hardware noise.';
    render(<ExplanationPanel title="What this means" explanation={{ ...explanation, beginner: ideal }} />);

    await user.click(term('noise'));

    expect(screen.getByText(/^Unwanted errors that change results/)).toHaveTextContent(
      'A simulator can leave it out, or add it on purpose to show its effect.'
    );
    expect(screen.queryByText(/here, the simulator adds it/i)).not.toBeInTheDocument();
  });
});
