/**
 * The library's stylesheet beside those of a page: its parts look the same wherever the page reads it, before
 * pilot-ui's and the page's own or after them, off a phone and on one. And the outline of the focus in the
 * popover is that of its own surface, where the bar around it has another for all that is in it.
 */

import { expect, onTestFinished, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { cssColour } from 'pilot-ui/testing/colours';
import { barOf } from '../tests/bar';
import turned from '../tests/turned.css?inline';
import { usageOf } from './testing/usage';

/** A usage that has every part of the popover drawn, an overrule given among them. */
const EVERY_PART = usageOf({
  as_of: '2026-10-20T07:20:00Z',
  ahead: { ahead_of: 0.9, offers: [{ kind: 'allowance', target: 0.95 }, { kind: 'run_out', target: null }], given: { id: 1, kind: 'allowance' } },
});

/** The bar with the ring's popover open, the focus on the overrule that is given. */
async function focused() {
  const drawn = await barOf(EVERY_PART);
  const given = drawn.popover.getByTestId('shell.usage.ahead.allowance');
  await drawn.ring.click();
  await userEvent.tab();
  await expect.element(given).toHaveFocus();
  return { ...drawn, given };
}

/** Has the page read the library's stylesheet before the others, to the test's end. */
function turnTheOrder(): void {
  const own = document.querySelector<HTMLStyleElement>('style[data-vite-dev-id$="/tests/page.css"]')!;
  const other = document.createElement('style');
  other.textContent = turned;
  own.sheet!.disabled = true;
  document.head.append(other);
  onTestFinished(() => {
    other.remove();
    own.sheet!.disabled = false;
  });
}

/** Every style that each element of the ring and its popover has, by its name, what stands before and after it among them. */
function stylesIn(anchor: Element): Record<string, string>[] {
  return [anchor, ...anchor.querySelectorAll('*')].flatMap((element) =>
    [undefined, '::before', '::after'].map((part) => {
      const style = getComputedStyle(element, part);
      return { of: `${element.getAttribute('class') ?? element.localName}${part ?? ''}`, ...Object.fromEntries([...style].map((name) => [name, style.getPropertyValue(name)])) };
    }),
  );
}

test.each([
  ['off a phone', 1280, 720],
  ['on a phone', 390, 844],
])('the ring and its popover look the same where a page reads the library’s stylesheet first, %s', async (_, width, height) => {
  await page.viewport(width, height);
  const { ring } = await focused();
  const anchor = ring.element().parentElement!;
  const before = stylesIn(anchor);
  expect(before.length).toBeGreaterThan(100);

  turnTheOrder();

  expect(stylesIn(anchor)).toEqual(before);
});

test('the focus in the popover is outlined in the theme’s ring, and on the ring itself as the bar has it', async () => {
  const { ring, popover, given } = await focused();
  const outlineOf = (element: Element) => getComputedStyle(element).outlineColor;
  expect(outlineOf(given.element())).toBe(cssColour('hsl(var(--ring))'));

  await userEvent.keyboard('{Escape}');
  await expect.element(popover).not.toBeInTheDocument();
  (ring.element() as HTMLElement).focus();
  await expect.element(ring).toHaveFocus();
  expect(outlineOf(ring.element())).toBe('rgb(255, 255, 255)');
});
