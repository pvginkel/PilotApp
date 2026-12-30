/**
 * The tools of a series' window in the card's bar (F164.5): they stand after the presentation, pan by
 * half of what is in view, zoom by two and fit the whole axis, over time and in order; Undo goes back
 * over each zoom, the wheel's among them, to its exact window, a pan being none, and says how many
 * there are; and the words of what is in view, whole in their tooltip. The view holds its state here:
 * that a move reaches the address in place of its entry, and what a tab keeps of Undo, is
 * tests/dashboard/window.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import { cdp } from 'vitest/browser';
import { figure } from '@/lib/dashboard/figures';
import type { Series } from '@/lib/dashboard/series-layout';
import type { ViewState } from '@/lib/dashboard/state';
import { placeOn, pointAt, tipHeads, tipLines } from '@/testing/chart-pointer';
import { stopClock } from 'pilot-ui/testing/clock';
import { HeadedView } from '@/testing/dash';
import { day, ordered, seriesAt } from '@/testing/dashboard-series';
import { mount } from '@/testing/mount';

/** Twenty days, by the day. */
const DAYS = 20;
const POINTS = Array.from({ length: DAYS }, (_, at) => day(at + 1, []));
const BY_DAY = 't=all&by=project&p=time,day&m=cost.sum&col=none';
const byDay = (state: ViewState) => seriesAt(state, POINTS, { 'cost.sum': POINTS.map((_, at) => 1 + at) });

/** The view of the days from `first` to `last`, as an address writes it. */
const inDays = (first: number, last: number) => `${BY_DAY}&z=${Date.parse(POINTS[first].starts_at!) / 1000},${Date.parse(POINTS[last].ends_at!) / 1000}`;

/** The view at `from` on `answer` with its card's head, by its tools, and the states its moves came to. */
async function viewAt(from: string, answer: (state: ViewState) => Series) {
  const onState = vi.fn<(state: string, replace: boolean) => void>();
  const screen = await mount(<HeadedView cardHead from={from} answer={answer} onState={onState} />);
  await expect.element(screen.getByTestId('dashboard.series')).toBeVisible();
  return {
    head: screen.getByTestId('dashboard.card.head'),
    tool: (tool: 'left' | 'right' | 'in' | 'fit') => screen.getByTestId(`dashboard.window.${tool}`),
    undo: screen.getByTestId('dashboard.window.undo'),
    words: screen.getByTestId('dashboard.window.words'),
    states: () => onState.mock.calls.map(([state]) => state),
  };
}

test('The tools stand after the presentation: they pan by half of what is in view, zoom by two and fit the whole axis; Undo goes back over each zoom to its exact window, a pan being none', async () => {
  const { head, tool, undo, words, states } = await viewAt(BY_DAY, byDay);
  expect(Array.from(head.element().children, (part) => part.getAttribute('data-testid') ?? (part.classList.contains('end') ? 'end' : 'left'))).toEqual(['left', 'dashboard.window', 'end']);
  expect(undo.query()).toBeNull();
  await expect.element(words).toMatchTextContent(/ · 20 days$/);
  await expect.element(words).toHaveAttribute('title', words.element().textContent);

  // The whole axis pans nowhere.
  await tool('right').click();
  expect(states()).toEqual([]);

  await tool('in').click();
  expect(states().at(-1)).toBe(inDays(5, 14));
  await tool('right').click();
  expect(states().at(-1)).toBe(inDays(10, 19));
  await tool('in').click();
  await tool('left').click();
  expect(states().at(-1)).toBe(inDays(10, 14));
  await tool('fit').click();
  expect(states().at(-1)).toBe(BY_DAY);
  await expect.element(tool('fit')).toHaveAttribute('title', 'Fit: The whole axis');

  await undo.click();
  expect(states().at(-1)).toBe(inDays(10, 14));
  await undo.click();
  expect(states().at(-1)).toBe(inDays(10, 19));
  await expect.element(undo).toHaveAttribute('title', expect.stringMatching(/\(1 step\)/));
  await undo.click();
  expect(states().at(-1)).toBe(BY_DAY);
  expect(undo.query()).toBeNull();
});

test('A tool pressed ends the wheel’s turn and finds its window written, and Undo beside it goes back over both', async () => {
  // The wheel's turn has no rest of its own to end by.
  stopClock();
  const { tool, undo, words, states } = await viewAt(BY_DAY, byDay);
  const at = placeOn(5.5, DAYS);
  await pointAt(at);
  // With Ctrl held, as the browser's protocol counts the keys.
  await cdp().send('Input.dispatchMouseEvent', { type: 'mouseWheel', ...at, deltaX: 0, deltaY: -200, modifiers: 2 });
  await expect.element(words).toMatchTextContent(/ of 20 days \(zoomed\)$/);
  expect(states()).toEqual([]);

  // A zoom from the wheel's window by the tools, at once.
  await tool('in').click();

  // Half of the wheel's nine days.
  await expect.element(words).toMatchTextContent(/ · 4 of 20 days \(zoomed\)$/);
  await expect.element(undo).toHaveAttribute('title', expect.stringMatching(/\(2 steps\)/));
  await undo.click();
  await undo.click();
  expect(states().at(-1)).toBe(BY_DAY);
  expect(states()).toHaveLength(4);
});

test('The tools zoom a series in order, its points in view with their items and its time axis', async () => {
  const turns = Array.from({ length: 12 }, (_, at) => ordered(`2026-11-12T${String(at).padStart(2, '0')}:00:00Z`, [], { label: `#${at + 1} Sort the spices` }));
  const costs = turns.map((_, at) => (at + 1) / 10);
  const { tool, words } = await viewAt('t=all&by=pturn&p=order&m=cost.sum&col=none', (state) => seriesAt(state, turns, { 'cost.sum': costs }));
  await expect.element(words).toMatchTextContent(/ · 12 Pilot turns$/);

  await tool('in').click();

  await expect.element(words).toMatchTextContent(/ · 6 of 12 Pilot turns \(zoomed\)$/);
  await pointAt(placeOn(0.5, 6));
  expect(tipHeads()[0]).toBe(turns[3].label);
  expect(tipLines()[1]).toContain(`Cost: ${figure('usd', costs[3])}`);
});
