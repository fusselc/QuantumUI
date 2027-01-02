import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { WelcomePanel } from '../WelcomePanel';
import { expectNoAxeViolations } from '../../test/axe';

describe('WelcomePanel', () => {
  it('says what QuantumUI does and that it is private and simulated, with no axe violations', async () => {
    const { container } = render(<WelcomePanel canStart />);

    expect(screen.getByRole('heading', { name: 'Welcome to QuantumUI' })).toBeInTheDocument();
    expect(screen.getByText(/Everything runs on a simulator on this computer/)).toHaveTextContent('nothing is published');
    await expectNoAxeViolations(container);
  });
});
