import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { StatusBadge } from '../StatusBadge';
import { PromptBox } from '../PromptBox';
import { TemplateCard } from '../TemplateCard';
import { Template } from '../../types';
import { expectNoAxeViolations } from '../../test/axe';

const sampleTemplate: Template = {
  template_id: 'bell-entanglement',
  name: 'Bell State Entanglement',
  description: 'Entangles two qubits into a maximally correlated Bell pair using Hadamard and CNOT gates.',
  difficulty: 'beginner',
  category: 'Entanglement',
  prompt_text: 'Create a 2-qubit Bell state and measure both qubits.',
  suggestion_chips: ['Swap initial state with X gate', 'Try changing CNOT control target'],
  qiskit_code: 'from qiskit import QuantumCircuit\nqc = QuantumCircuit(2, 2)\nqc.h(0)\nqc.cx(0, 1)\nqc.measure([0, 1], [0, 1])\n',
  circuit_description: 'Hadamard on qubit 0 followed by CNOT from qubit 0 to qubit 1 and measurement.',
  explanation_by_level: {
    beginner: 'Entangles two qubits.',
    intermediate: 'Creates the |Phi+> Bell state.',
    technical: 'Applies CX(0, 1) * H(0) to |00>.',
  },
};

describe('StatusBadge', () => {
  it.each(['Draft', 'Complete', 'Failed'] as const)(
    'renders accessible status role and label for %s',
    (status) => {
      render(<StatusBadge status={status} />);
      const badge = screen.getByRole('status', { name: `Status: ${status}` });
      expect(badge).toBeInTheDocument();
      expect(badge).toHaveTextContent(status);
    }
  );
});

describe('PromptBox', () => {
  it('disables submit when prompt is empty or whitespace and submits when populated', async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();

    const { rerender } = render(
      <PromptBox
        promptText="   "
        onPromptChange={vi.fn()}
        onSubmit={onSubmit}
        suggestionChips={[]}
        activity="idle"
      />
    );

    const submitButton = screen.getByRole('button', { name: /generate circuit/i });
    expect(submitButton).toBeDisabled();

    rerender(
      <PromptBox
        promptText="Create a Bell state"
        onPromptChange={vi.fn()}
        onSubmit={onSubmit}
        suggestionChips={[]}
        activity="idle"
      />
    );

    expect(submitButton).toBeEnabled();
    await user.click(submitButton);
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  it('invokes onPromptChange when clicking a suggestion chip and disables controls while loading', async () => {
    const user = userEvent.setup();
    const onPromptChange = vi.fn();

    const { rerender } = render(
      <PromptBox
        promptText="Create a Bell state"
        onPromptChange={onPromptChange}
        onSubmit={vi.fn()}
        suggestionChips={sampleTemplate.suggestion_chips}
        activity="idle"
      />
    );

    await user.click(screen.getByRole('button', { name: 'Swap initial state with X gate' }));
    expect(onPromptChange).toHaveBeenCalledWith('Swap initial state with X gate');

    rerender(
      <PromptBox
        promptText="Create a Bell state"
        onPromptChange={onPromptChange}
        onSubmit={vi.fn()}
        suggestionChips={sampleTemplate.suggestion_chips}
        activity="generating"
      />
    );

    expect(screen.getByLabelText(/describe your quantum experiment/i)).toBeDisabled();
    expect(screen.getByRole('button', { name: /generate circuit/i })).toHaveAttribute('aria-disabled', 'true');
    expect(screen.getByRole('status')).toHaveTextContent('Turning your idea into a quantum circuit...');
  });

  it('has no axe accessibility violations', async () => {
    const { container } = render(
      <PromptBox
        promptText="Create a Bell state"
        onPromptChange={vi.fn()}
        onSubmit={vi.fn()}
        suggestionChips={sampleTemplate.suggestion_chips}
        activity="idle"
      />
    );

    await expectNoAxeViolations(container);
  });
});

describe('TemplateCard', () => {
  it('supports click and keyboard selection with aria-pressed state', async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();

    render(
      <TemplateCard
        template={sampleTemplate}
        isSelected={true}
        onSelect={onSelect}
      />
    );

    const card = screen.getByRole('button', { name: /bell state entanglement/i });
    expect(card).toHaveAttribute('aria-pressed', 'true');
    expect(card).toHaveTextContent('beginner');
    expect(card).toHaveTextContent('Entanglement');

    await user.click(card);
    card.focus();
    await user.keyboard('{Enter}');
    await user.keyboard(' ');

    expect(onSelect).toHaveBeenCalledTimes(3);
    expect(onSelect).toHaveBeenLastCalledWith(sampleTemplate);
  });

  it('has no axe accessibility violations', async () => {
    const { container } = render(
      <TemplateCard
        template={sampleTemplate}
        isSelected={false}
        onSelect={vi.fn()}
      />
    );

    await expectNoAxeViolations(container);
  });
});
