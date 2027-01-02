import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { TryNextPanel } from '../TryNextPanel';
import { expectNoAxeViolations } from '../../test/axe';

describe('TryNextPanel', () => {
  it('offers each suggestion and the shot count, with no axe violations', async () => {
    const user = userEvent.setup();
    const onSuggestion = vi.fn();
    const onChangeShots = vi.fn();
    const { container } = render(
      <TryNextPanel suggestions={['Flip a coin', 'Add noise']} onSuggestion={onSuggestion} onChangeShots={onChangeShots} blocked={false} />
    );

    await user.click(screen.getByRole('button', { name: 'Add noise' }));
    await user.click(screen.getByRole('button', { name: 'Change the number of shots' }));

    expect(onSuggestion).toHaveBeenCalledExactlyOnceWith('Add noise');
    expect(onChangeShots).toHaveBeenCalledTimes(1);
    await expectNoAxeViolations(container);
  });
});
