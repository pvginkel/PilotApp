/**
 * The usage ring (F196): the week's share of the subscription's quota on the blue bar of a page. White,
 * amber from 75% and red from 90%, its filled part outlined, its share its accessible name and no figure
 * on it, empty while there is no share to show; a notch where the work will next stop. Its popover is
 * usage-popover.browser.test.tsx's.
 */

import { describe, expect, test } from 'vitest';
import type { Locator } from 'vitest/browser';
import { boxOf } from 'pilot-ui/testing/boxes';
import { computedColour, cssColour } from 'pilot-ui/testing/colours';
import { barOf } from '../tests/bar';
import { usageOf } from './testing/usage';

const EMPTY = 'The week’s usage: no figure to show';
const named = (percent: number) => `The week’s usage: ${percent}% of the quota`;

/** The ring's colours: under 75%, from there and from 90%. */
const WHITE = '#fff';
const AMBER = 'hsl(36 95% 66%)';
const RED = 'hsl(359 92% 67%)';

const strokeOf = (part: Locator) => getComputedStyle(part.element()).stroke;

/** How much of the ring is filled, in per cent, as it is drawn. */
const filled = (arc: Locator) => parseFloat(arc.element().getAttribute('stroke-dasharray')!);

/** Where the notch stands on the ring, in per cent of the way round from its top, as it is drawn. */
function notchAt(notch: Locator): number {
  const [x, y] = /L([\d.]+) ([\d.]+)$/.exec(notch.element().getAttribute('d')!)!.slice(1).map(Number);
  const turn = Math.atan2(y - 18, x - 18) / (2 * Math.PI);
  return Math.round(((turn + 1) % 1) * 100);
}

describe('The usage ring', () => {
  test('takes amber from 75% and red from 90%, its filled part outlined in its colour a quarter black, its share its name and no figure on it', async () => {
    const { ring, track, arc, edge, notch, show } = await barOf(usageOf());
    for (const [share, colour] of [
      [0.74, WHITE],
      [0.75, AMBER],
      [0.89, AMBER],
      [0.9, RED],
    ] as const) {
      await show(usageOf({ share }));
      await expect.element(ring).toHaveAccessibleName(named(Math.round(share * 100)));
      expect(ring.element().textContent).toBe('');
      await expect.element(ring).not.toHaveAttribute('title');
      expect(strokeOf(arc)).toBe(cssColour(colour));
      const [fill, outline] = [arc, edge].map((part) => computedColour(strokeOf(part)));
      for (const [channel, value] of outline.entries()) expect(Math.abs(value - fill[channel] * 0.75)).toBeLessThanOrEqual(1);
      expect(filled(arc)).toBeCloseTo(share * 100, 5);
    }
    // What isn't filled is the white, fainter, and the notch is cut out in the bar's own blue.
    expect(strokeOf(track)).toBe('rgba(255, 255, 255, 0.28)');
    expect(strokeOf(notch)).toBe(cssColour('hsl(var(--primary))'));
    const { width, height } = boxOf(ring);
    expect(width).toBeCloseTo(30.7, 1);
    expect(height).toBeCloseTo(30.7, 1);
  });

  test('has its notch where the work next stops, though the share stands, and none where it stops nowhere', async () => {
    const { ring, notch, show } = await barOf(usageOf({ share: 0.9, stops_at: 0.9 }));
    expect(notchAt(notch)).toBe(90);
    await show(usageOf({ share: 0.9, stops_at: 0.95 }));
    expect(notchAt(notch)).toBe(95);
    await show(usageOf({ share: 0.9, stops_at: null }));
    expect(notch.query()).toBeNull();
    await expect.element(ring).toHaveAccessibleName(named(90));
  });

  test('is empty before the usage is read and while there is no share to show, its name saying so', async () => {
    const { ring, track, arc, edge, notch, show } = await barOf(undefined);
    await expect.element(ring).toHaveAccessibleName(EMPTY);
    expect(notch.query()).toBeNull();

    await show(usageOf({ share: 0.8 }));
    await expect.element(ring).toHaveAccessibleName(named(80));
    await expect.element(arc).toBeInTheDocument();
    await expect.element(edge).toBeInTheDocument();

    await show(usageOf({ share: null }));
    await expect.element(ring).toHaveAccessibleName(EMPTY);
    expect(arc.query()).toBeNull();
    expect(edge.query()).toBeNull();
    await expect.element(track).toBeVisible();
  });
});
