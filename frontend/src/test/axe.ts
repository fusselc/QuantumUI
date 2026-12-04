import axe from 'axe-core';
import { expect } from 'vitest';

export async function expectNoAxeViolations(container: HTMLElement): Promise<void> {
  const results = await axe.run(container, {
    rules: {
      // jsdom does not implement CSS layout/canvas rendering needed for color-contrast
      'color-contrast': { enabled: false },
    },
  });
  expect(results.violations).toEqual([]);
}
