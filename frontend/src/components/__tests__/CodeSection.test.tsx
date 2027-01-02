import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { CodeSection } from '../CodeSection';
import { expectNoAxeViolations } from '../../test/axe';

describe('CodeSection', () => {
  it('starts closed, opens and closes from one labelled button, with no axe violations', async () => {
    const user = userEvent.setup();
    const { container } = render(<CodeSection><p>the code</p></CodeSection>);
    const toggle = screen.getByRole('button', { name: 'See and edit the code' });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.getByText('the code')).not.toBeVisible();
    await expectNoAxeViolations(container);

    await user.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('the code')).toBeVisible();
    await expectNoAxeViolations(container);

    await user.keyboard('{Enter}');
    expect(screen.getByText('the code')).not.toBeVisible();
  });
});
