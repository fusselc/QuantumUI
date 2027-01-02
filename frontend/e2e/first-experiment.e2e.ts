import { expect, test, type Page } from '@playwright/test';

// These tests use the keyboard only: no clicks and no scripted focus.

const isPhone = (page: Page) => (page.viewportSize()?.width ?? 0) < 768;

/** What has focus, and whether a sighted keyboard user can see it. */
function focused(page: Page) {
  return page.evaluate(() => {
    const element = document.activeElement as HTMLElement;
    const box = element.getBoundingClientRect();
    const style = getComputedStyle(element);
    const header = document.querySelector('.app-header')?.getBoundingClientRect().bottom ?? 0;
    const inHeader = Boolean(element.closest('.app-header'));
    const label = element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement || element instanceof HTMLSelectElement
      ? element.labels?.[0]?.textContent
      : undefined;
    return {
      name: (element.getAttribute('aria-label') ?? label ?? element.textContent ?? '').trim().replace(/\s+/g, ' '),
      tag: element.tagName,
      // A control taller than the screen only has to show its start.
      inView: box.top >= (inHeader ? 0 : header) - 1 && Math.min(box.bottom, box.top + 44) <= innerHeight + 1,
      outline: style.outlineStyle === 'none' ? 0 : parseFloat(style.outlineWidth),
    };
  });
}

/** Presses Tab (or Shift+Tab) until the named control has focus. Every stop on the way must be visible. */
async function tabTo(page: Page, name: RegExp, limit = 60, key = 'Tab'): Promise<number> {
  for (let presses = 1; presses <= limit; presses += 1) {
    await page.keyboard.press(key);
    const stop = await focused(page);
    expect(stop.tag, `focus was lost on the way to ${name}`).not.toBe('BODY');
    expect(stop.inView, `"${stop.name.slice(0, 60)}" has focus but is out of view`).toBe(true);
    expect(stop.outline, `"${stop.name.slice(0, 60)}" has no visible focus outline`).toBeGreaterThanOrEqual(2);
    if (name.test(stop.name)) return presses;
  }
  throw new Error(`${name} was not reached in ${limit} Tabs`);
}

const heading = (page: Page, name: string) => page.getByRole('heading', { name, exact: true });
const badge = (page: Page, status: string) => page.getByRole('status', { name: `Status: ${status}`, exact: true });

async function openTemplate(page: Page, name: RegExp) {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Welcome to QuantumUI' })).toBeVisible();
  await expect(page.locator('.template-card')).not.toHaveCount(0);
  if (isPhone(page)) {
    await tabTo(page, /^Show templates$/);
    await page.keyboard.press('Enter');
  }
  await tabTo(page, name);
  await page.keyboard.press('Enter');
  await expect(heading(page, 'Circuit')).toBeFocused();
  await expect(heading(page, 'Circuit')).toBeInViewport();
}

async function run(page: Page) {
  await tabTo(page, /^Run on local simulator$/);
  await page.keyboard.press('Enter');
  await expect(heading(page, 'Results')).toBeFocused({ timeout: 20_000 });
  await expect(heading(page, 'Results')).toBeInViewport();
  await expect(badge(page, 'Complete')).toBeVisible();
  // The heading alone is not the result: the counts must be on screen too.
  await expect(page.locator('.histogram-row').last()).toBeInViewport({ ratio: 1 });
}

test('finishes a first experiment', async ({ page }) => {
  await openTemplate(page, /^The Quantum Link/);
  await run(page);
  await expect(heading(page, 'What this means')).toBeVisible();

  await tabTo(page, /^Download Jupyter notebook$/);
  const notebook = page.context().waitForEvent('response', (response) => response.url().includes('/export/notebook'));
  await page.keyboard.press('Enter');
  expect((await notebook).status()).toBe(200);
});

test('keeps focus clear of the header when going back up the page', async ({ page }) => {
  await openTemplate(page, /^The Quantum Link/);
  await run(page);
  await tabTo(page, /^Download Jupyter notebook$/);
  await tabTo(page, /^Describe your quantum experiment/, 60, 'Shift+Tab');
});

test('keeps focus on Run while the run is in progress', async ({ page }) => {
  await openTemplate(page, /^The Quantum Coin Flipper/);
  let release: () => void = () => {};
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route('**/execute', async (route) => {
    await held;
    await route.continue();
  });

  await tabTo(page, /^Run on local simulator$/);
  await page.keyboard.press('Enter');
  await expect(badge(page, 'Running (Simulator)')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Run on local simulator' })).toBeFocused();

  release();
  await expect(heading(page, 'Results')).toBeFocused({ timeout: 20_000 });
});

for (const [name, card] of [['coin flip', /^The Quantum Coin Flipper/], ['Bell state', /^The Quantum Link/]] as const) {
  test(`shows Run without scrolling for the ${name}`, async ({ page }) => {
    test.skip(isPhone(page), 'A phone screen is too short for the circuit and Run together.');
    await openTemplate(page, card);

    await expect(page.getByRole('button', { name: 'Run on local simulator' })).toBeInViewport({ ratio: 1 });
    expect(await page.evaluate(() => scrollY)).toBe(0);
  });
}

test('reaches Run within 9 Tabs of opening an experiment', async ({ page }) => {
  await openTemplate(page, /^The Quantum Link/);
  expect(await tabTo(page, /^Run on local simulator$/)).toBeLessThanOrEqual(9);
});

test('edits and runs code', async ({ page }) => {
  await openTemplate(page, /^The Quantum Coin Flipper/);
  await run(page);
  await tabTo(page, /^See and edit the code$/);
  await page.keyboard.press('Enter');
  await tabTo(page, /^Generated Qiskit Code$/);
  await page.keyboard.press('Control+A');
  await page.keyboard.insertText(
    'from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nqc.x(0)\nqc.measure(0, 0)\n'
  );
  await expect(page.getByText('These results are from before your edit.')).toBeVisible();

  await tabTo(page, /^Run this code$/, 1);
  await page.keyboard.press('Enter');

  await expect(heading(page, 'Results')).toBeFocused({ timeout: 20_000 });
  await expect(page.getByText('1024 shots (100.0%)', { exact: true })).toBeVisible();
});

test('says why code cannot run when it is checked', async ({ page }) => {
  await openTemplate(page, /^The Quantum Coin Flipper/);
  await tabTo(page, /^See and edit the code$/);
  await page.keyboard.press('Enter');
  await tabTo(page, /^Generated Qiskit Code$/);
  await page.keyboard.press('Control+A');
  await page.keyboard.insertText('from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nqc.h(5)\nqc.measure(0, 0)\n');

  await tabTo(page, /^Re-Validate$/, 20, 'Shift+Tab');
  await page.keyboard.press('Enter');

  await expect(page.getByText('Validation Issues Detected:')).toBeVisible();
  await expect(page.locator('.error-list')).toContainText('out of range');
  await expect(page.getByText('Validation Passed')).toHaveCount(0);
});

test('opens a suggestion after a run', async ({ page }) => {
  await openTemplate(page, /^The Quantum Link/);
  await run(page);

  await tabTo(page, /^Entangle three qubits$/);
  await page.keyboard.press('Enter');

  await expect(heading(page, 'Circuit')).toBeFocused();
  await expect(page.getByText('Matched: GHZ State (3 qubits)')).toBeVisible();
  await run(page);
});

test('reads and closes a definition with Escape', async ({ page }) => {
  await openTemplate(page, /^The Quantum Coin Flipper/);
  await tabTo(page, /^superposition$/);
  await page.keyboard.press('Enter');
  await expect(page.getByText(/^A combination of 0 and 1/)).toBeVisible();

  await page.keyboard.press('Escape');

  await expect(page.getByText(/^A combination of 0 and 1/)).toBeHidden();
  await expect(page.getByRole('button', { name: 'superposition', exact: true })).toBeFocused();
});

/** Whether the element is on screen and not hidden under anything. */
const uncovered = (element: Element) => {
  const box = element.getBoundingClientRect();
  const top = document.elementFromPoint(box.left + box.width / 2, box.top + Math.min(box.height / 2, 22));
  return element.contains(top);
};

test('shows why a run failed without hiding the button that failed', async ({ page }) => {
  await openTemplate(page, /^The Quantum Coin Flipper/);
  await page.route('**/execute', (route) => route.abort());
  await tabTo(page, /^See and edit the code$/);
  await page.keyboard.press('Enter');

  for (const [tabs, button] of [['Shift+Tab', 'Run on local simulator'], ['Tab', 'Run this code']] as const) {
    await tabTo(page, new RegExp(`^${button}$`), 60, tabs);
    // The worst case: the button is at the very bottom, where the error appears.
    await page.getByRole('button', { name: button, exact: true }).evaluate((element) => element.scrollIntoView({ block: 'end' }));
    await page.keyboard.press('Enter');
    const alert = page.getByRole('alert');
    await expect(alert).toContainText('QuantumUI could not reach its local server.');
    await expect(alert).toBeInViewport({ ratio: 1 });
    const focusedButton = page.getByRole('button', { name: button, exact: true });
    await expect(focusedButton).toBeFocused();
    await expect.poll(() => focusedButton.evaluate(uncovered)).toBe(true);
  }
});

test('keeps focus visible on a screen 320 pixels wide', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  await openTemplate(page, /^The Quantum Link/);
  await run(page);
  await expect.poll(() => heading(page, 'Results').evaluate(uncovered)).toBe(true);
  await tabTo(page, /^Describe your quantum experiment/, 60, 'Shift+Tab');
});
