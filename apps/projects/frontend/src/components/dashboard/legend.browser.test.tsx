/**
 * The legend lights the color's values (F164.4), on the rows and on a series: a press on a label lights
 * its value and mutes the rest, in the chart too, in place of the entry; no label is faint. While the
 * pointer is over a label the chart and the legend show what lighting its value would do, and nothing
 * between two labels, until it leaves the legend; that is shown and not done. The value of none and the
 * values folded into one light as any other, and a drag that zooms draws the marks as lit as they were.
 * Which values a press lights is lit.test.ts's.
 */

import { describe, expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import type { Rows } from '@/lib/dashboard/rows-layout';
import type { ViewState } from '@/lib/dashboard/state';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { HeadedView } from '@/testing/dash';
import { answered, answerOf, row } from '@/testing/dashboard';
import { colored, ordered, seriesAt } from '@/testing/dashboard-series';
import { mount } from '@/testing/mount';
import { fills, panelOf, strengths } from '@/testing/plot';

const CHAT = 'Project chat';
const RIDES = '#2 Tidy the ride notes';
const SPICES = '#2 Sort the spices';

type Color = NonNullable<Rows['color']>;

/** The bikes, all of it the color's first value, and the recipes, of the other two. */
const split = (color: Color, state: string): Rows =>
  answerOf([answered('cost.sum', 'Cost')], [row('bikes', 'Bikes', [1.18], { split: [[1.18, 0, 0]] }), row('recipes', 'Recipes', [1.11], { split: [[0, 0.86, 0.25]] })], { address: `#dash/${state}`, color });

const value = (key: string | null, label: string | null, total: number, others = 0) => ({ key, label, total, others });

const SESSIONS: Color = { key: 'psession', label: 'Pilot session', values: [value('s1', RIDES, 1.18), value('s2', SPICES, 0.86), value('s3', CHAT, 0.25)] };

/** The view at `from`, which goes where the legend moves it, by the parts its legend and its bars have. */
async function rowsIn(color: Color, from: string) {
  const onState = vi.fn<(state: string, replace: boolean) => void>();
  const answer = split(color, from);
  const screen = await mount(<HeadedView from={from} answer={() => answer} onState={onState} />);
  const legend = screen.getByTestId('dashboard.legend');
  const values = screen.getByTestId('dashboard.legend.value');
  const bars = screen.getByTestId('dashboard.row').css('rect.bseg');
  await expect.element(values).toHaveLength(3);
  await expect.element(bars).toHaveLength(3);
  const labels = (of: (label: Element) => boolean) => values.elements().filter(of).map((label) => label.childNodes[1].textContent);
  return {
    screen,
    onState,
    legend,
    values,
    bars,
    label: (text: string) => values.filter({ hasText: text }),
    /** The labels lit while others are muted, by their hover's look, and by what they tell a screen reader. */
    lit: () => ({ look: labels((label) => label.classList.contains('on')), pressed: labels((label) => label.getAttribute('aria-pressed') === 'true') }),
  };
}

const both = (...labels: string[]) => ({ look: labels, pressed: labels });

describe('On the rows', () => {
  const from = 't=all&by=project&m=cost.sum&col=psession';

  test('a press lights a value alone, another lights that as well, one on a lit value mutes it, and on the last lights all; in place of the entry', async () => {
    const { onState, values, bars, label, lit } = await rowsIn(SESSIONS, from);
    // The bikes first, all of them the ride notes; then the spices and the chat.
    expect(textsOf(values)).toEqual([expect.stringMatching(/^#2 Tidy the ride notes/), expect.stringMatching(/^#2 Sort the spices/), expect.stringMatching(/^Project chat/)]);
    expect(strengths(bars)).toEqual([1, 1, 1]);
    expect(lit()).toEqual(both());

    await label(SPICES).click();
    expect(strengths(bars)).toEqual([0.3, 1, 0.3]);
    expect(lit()).toEqual(both(SPICES));

    await label(CHAT).click();
    expect(strengths(bars)).toEqual([0.3, 1, 1]);
    expect(lit()).toEqual(both(SPICES, CHAT));

    await label(SPICES).click();
    expect(strengths(bars)).toEqual([0.3, 0.3, 1]);
    expect(lit()).toEqual(both(CHAT));

    await label(CHAT).click();
    expect(strengths(bars)).toEqual([1, 1, 1]);
    expect(lit()).toEqual(both());
    expect(onState.mock.calls).toEqual([
      [`${from}&lit=s2`, true],
      [`${from}&lit=s2,s3`, true],
      [`${from}&lit=s3`, true],
      [from, true],
    ]);
  });

  test('over a label the chart and the legend show what lighting its value would do, going straight to the next label’s and back as the pointer leaves the legend; after a press, what was done', async () => {
    const { screen, onState, legend, bars, label, lit } = await rowsIn(SESSIONS, from);

    await label(RIDES).hover();
    await expect.poll(() => strengths(bars)).toEqual([1, 0.3, 0.3]);
    // Shown, not done: no label is pressed.
    expect(lit()).toEqual({ look: [RIDES], pressed: [] });
    expect(onState).not.toHaveBeenCalled();
    await expect.element(label(RIDES)).toHaveAttribute('title', 'Light this one alone, the rest muted');

    // Every step of the way to the next label shows one value lit, the one or the other.
    const seen: number[] = [];
    const observer = new MutationObserver(() => seen.push(legend.element().querySelectorAll('.on').length));
    observer.observe(legend.element(), { subtree: true, attributes: true, attributeFilter: ['class'] });
    const [at, to] = [label(RIDES), label(SPICES)].map((each) => boxOf(each)).map(({ left, top, width, height }) => ({ x: left + width / 2, y: top + height / 2 }));
    await userEvent.pointer(Array.from({ length: 40 }, (_, step) => ({ coords: { x: at.x + ((to.x - at.x) * (step + 1)) / 40, y: at.y + ((to.y - at.y) * (step + 1)) / 40 } })));
    await expect.poll(() => strengths(bars)).toEqual([0.3, 1, 0.3]);
    observer.disconnect();
    expect(seen).toEqual([1]);

    await userEvent.pointer({ coords: to, keys: '[MouseLeft]' });
    await expect.poll(lit).toEqual(both(SPICES));
    // Pressed again under the pointer that stands on it, all are lit, and shown so.
    await userEvent.pointer({ coords: to, keys: '[MouseLeft]' });
    await expect.poll(() => strengths(bars)).toEqual([1, 1, 1]);
    expect(lit()).toEqual(both());

    await label(CHAT).hover();
    await expect.poll(() => strengths(bars)).toEqual([0.3, 0.3, 1]);
    await screen.getByTestId('dashboard.heads.by').hover();
    await expect.poll(() => strengths(bars)).toEqual([1, 1, 1]);
    expect(onState.mock.calls).toEqual([
      [`${from}&lit=s2`, true],
      [from, true],
    ]);
  });

  test('the value of none lights as any other, and the values folded into one as one', async () => {
    const written = 't=all&by=project&m=cost.sum&col=errand';
    const errands = { key: 'errand', label: 'Errand', values: [value('e1', 'Tidy the ride notes', 1.18), value(null, '(No Errand)', 0.86), value(null, '4 other values', 0.25, 4)] };
    const { onState, bars, label } = await rowsIn(errands, written);

    await label('(No Errand)').click();
    expect(strengths(bars)).toEqual([0.3, 1, 0.3]);
    await expect.element(label('(No Errand)')).toHaveAttribute('aria-pressed', 'true');
    await label('(No Errand)').click();
    await label('other values').click();

    expect(strengths(bars)).toEqual([0.3, 0.3, 1]);
    expect(bars.elements().map((bar) => (bar as SVGRectElement).style.fill)).toEqual(['var(--series-0)', 'var(--series-1)', 'var(--series-other)']);
    expect(onState.mock.calls).toEqual([
      [`${written}&lit=~`, true],
      [written, true],
      [`${written}&lit=${encodeURIComponent('…')}`, true],
    ]);
  });
});

test('On a series a value muted has its columns and its points’ dots faint, and a drag that zooms leaves it so', async () => {
  const from = 't=all&by=pturn&p=order&m=cost.sum&m=r:overhead&col=source';
  // Six turns, two of each source, the cost and the ratio of a turn all of its own.
  const turns = Array.from({ length: 6 }, (_, at) => ordered(new Date(Date.UTC(2026, 10, 12, 10, 20 * at)).toISOString(), [], { split: [[0, 1, 2].map((source) => (source === at % 3 ? 1 : 0)), null], color: at % 3 }));
  const answer = (state: ViewState) => seriesAt(state, turns, { 'cost.sum': Array(6).fill(1), 'r:overhead': [0.2, 0.3, 0.4, 0.3, 0.2, 0.1] }, { color: colored(0, 0, 0) });
  const onState = vi.fn<(state: string, replace: boolean) => void>();
  const screen = await mount(<HeadedView cardHead from={from} answer={answer} onState={onState} />);
  await expect.element(screen.getByTestId('dashboard.series.panel')).toHaveLength(2);
  const values = screen.getByTestId('dashboard.legend.value');
  expect(values.elements()).toHaveLength(3);
  const { columns } = panelOf(screen, 0);
  const { dots } = panelOf(screen, 1);
  const faint = () => [strengths(columns), strengths(dots)];
  expect(faint()).toEqual([
    [1, 1, 1],
    [0.9, 0.9, 0.9],
  ]);

  await values.first().click();

  expect(fills(dots)).toEqual(['var(--series-0)', 'var(--series-1)', 'var(--series-2)']);
  expect(faint()).toEqual([
    [1, 0.3, 0.3],
    [0.9, 0.3, 0.3],
  ]);
  expect(onState.mock.calls).toEqual([[`${from}&lit=s0`, true]]);

  // Painted anew by a gesture, the marks stay as lit as they were.
  const { left, top, width } = boxOf(screen.getByTestId('dashboard.series.surface'));
  const half = Array.from({ length: 4 }, (_, step) => ({ coords: { x: left + 10 + ((width / 2 - 10) * (step + 1)) / 4, y: top + 60 } }));
  await userEvent.pointer([{ coords: { x: left + 10, y: top + 60 } }, { coords: { x: left + 10, y: top + 60 }, keys: '[MouseLeft>]' }, ...half]);
  await userEvent.pointer('[/MouseLeft]');
  await expect.element(screen.getByTestId('dashboard.window.undo')).toBeVisible();

  expect(onState).toHaveBeenCalledTimes(2);
  expect(fills(columns)).toEqual(['var(--series-0)', 'var(--series-1)', 'var(--series-2)']);
  expect(faint()).toEqual([
    [1, 0.3, 0.3],
    [0.9, 0.3, 0.3],
  ]);
});
