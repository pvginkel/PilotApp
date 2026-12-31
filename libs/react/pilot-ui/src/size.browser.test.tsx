/**
 * The UI's size (size.ts): the zoom that the page stands at, which a phone takes a step up until one of the five
 * is picked, and the one type scale under it.
 */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { keptInMemory } from '../tests/kept';
import { startSize, SIZES, useSize } from './size';
import { boxOf } from './testing/boxes';

/** The page's one size, which each test finds unpicked. */
const size = keptInMemory<number | null>(null);
startSize(size);

/** The type scale, xs to 2xl. */
const SCALE = ['12px', '13.5px', '15px', '16px', '17.5px', '20px'];

const scale = () => ['xs', 'sm', 'base', 'lg', 'xl', '2xl'].map((step) => getComputedStyle(document.documentElement).getPropertyValue(`--text-${step}`).trim());

/** The page's zoom, which the browser keeps to six digits and `--zoom` whole. */
function zoom(): number {
  const root = getComputedStyle(document.documentElement);
  const whole = Number(root.getPropertyValue('--zoom'));
  expect(Number(root.zoom)).toBeCloseTo(whole, 5);
  return whole;
}

/** The step that a component reads, and a pick of the next. */
function Step() {
  const [step, pick] = useSize(size);
  return (
    <button type="button" onClick={() => pick(step + 1)}>
      Step {step}
    </button>
  );
}

test('has one type scale, the desktop’s, which a phone takes at 107 %, its body reading 16 px; a window that crosses the phone’s query takes the other default', async () => {
  const screen = await render(<div style={{ height: 'var(--text-base)' }} data-testid="line" />);
  for (const { width, height, stands, body } of [
    { width: 390, height: 844, stands: 32 / 30, body: 16 },
    { width: 1280, height: 800, stands: 1, body: 15 },
    { width: 390, height: 844, stands: 32 / 30, body: 16 },
  ]) {
    await page.viewport(width, height);
    expect(zoom()).toBeCloseTo(stands, 6);
    expect(scale()).toEqual(SCALE);
    // In the window's pixels.
    expect(boxOf(screen.getByTestId('line')).height).toBeCloseTo(body, 1);
  }
  expect(size.read()).toBeNull();
});

test('a step picked zooms the page at once, and holds off a phone and on one', async () => {
  const screen = await render(<Step />);
  const step = screen.getByRole('button');
  await expect.element(step).toHaveTextContent('Step 1');
  await page.viewport(390, 844);
  await expect.element(step).toHaveTextContent('Step 3');

  await step.click();
  expect(size.read()).toBe(4);
  expect(zoom()).toBeCloseTo(33 / 30, 6);
  await expect.element(step).toHaveTextContent('Step 4');
  await page.viewport(1280, 800);
  expect(zoom()).toBeCloseTo(33 / 30, 6);
  await expect.element(step).toHaveTextContent('Step 4');

  expect(SIZES).toHaveLength(5);
  for (const [picked, stands] of [29 / 30, 1, 31 / 30, 32 / 30, 33 / 30].entries()) {
    size.keep(picked);
    expect(zoom()).toBeCloseTo(stands, 6);
  }
  size.keep(null);
  expect(zoom()).toBe(1);
});
