/**
 * What the rows read as they are laid out (F163.3, F160.11), on the tally's figures: the peers'
 * median of each measure, in its format, its hover saying what the peers are; one measure's share of
 * All, or under Relative each figure as a multiple of the median; a row's name, and its time in the
 * engine's zone, not the browser's. How the chart draws them is rows-chart.browser.test.tsx's.
 */

import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';
import type { Measure } from '@/lib/dashboard/clip';
import { layOut, type Layout, type Rows } from '@/lib/dashboard/rows-layout';
import { stopClock } from 'pilot-ui/testing/clock';
import { answered, answerOf, row } from '@/testing/dashboard';

/** Every character 6 pixels wide. */
const measure: Measure = (text) => text.length * 6;

const laidOut = (answer: Rows, relative = false) => layOut(answer, { width: 1200, relative, all: false, measure, names: answer.measures.map(({ label }) => label), ringOf: () => null });

const figures = (layout: Layout) => layout.rows.map(({ cells }) => cells.map(({ text }) => text.words));

const COST = answered('cost.sum', 'Cost');

beforeEach(() => {
  stopClock('2026-11-26T12:00:00Z');
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe('The peers’ median', () => {
  const over = '2 ended projects';

  test('reads in its measure’s format, its hover saying what the peers are', () => {
    const { medians } = laidOut(
      answerOf(
        [
          answered('cost.sum', 'Cost', { median: 1.1426375, over }),
          answered('calls.count', 'Calls', { format: 'count', aggregate: 'count', median: 8, over }),
          answered('turns.count', 'Pilot turns', { format: 'count', aggregate: 'count', median: 2.5, over }),
        ],
        [row('p1', 'Bikes', [1.178595, 3, 1]), row('p2', 'Recipes', [1.10668, 13, 4])],
      ),
    );

    expect(medians.map(({ words }) => words)).toEqual(['median $1.14', 'median 8', 'median 2.5']);
    expect(medians.map(({ title }) => title)).toEqual(Array(3).fill("the peers' median, over 2 ended projects"));
  });
});

describe('A row’s figure', () => {
  const sessions = (measures: Rows['measures']) =>
    answerOf(measures, [row('s1', '#2 Tidy the ride notes', [1.178595, 3]), row('s2', '#2 Sort the spices', [0.859005, 10]), row('s3', 'Project chat', [0.247675, 3])]);
  const cost = answered('cost.sum', 'Cost', { median: 0.859005, over: '3 ended Pilot sessions' });
  const calls = answered('calls.count', 'Calls', { format: 'count', aggregate: 'count' });

  test('of one measure has its share of All after it, and of more none', () => {
    const layout = laidOut(sessions([cost]));

    expect(figures(layout)).toEqual([['$1.18 · 52%'], ['$0.86 · 38%'], ['$0.25 · 11%']]);
    expect(layout.all.words).toBe('All · 3');
    expect(layout.medians.map(({ words }) => words)).toEqual(['median $0.86']);
    expect(figures(laidOut(sessions([cost, calls])))).toEqual([['$1.18', '3'], ['$0.86', '10'], ['$0.25', '3']]);
  });

  test('of one measure that neither sums nor counts has no share', () => {
    expect(figures(laidOut(sessions([answered('cost.median', 'Cost (median)', { aggregate: 'median', stacks: false })])))).toEqual([['$1.18'], ['$0.86'], ['$0.25']]);
  });

  test('under Relative is a multiple of the peers’ median, All’s staying as it is, and a measure’s with no median its own', () => {
    const layout = laidOut(sessions([cost]), true);

    expect(figures(layout)).toEqual([['1.4×'], ['1.0×'], ['0.29×']]);
    expect(layout.all.words).toBe('All · 3 (absolute)');
    expect(layout.all.values.map(({ words }) => words)).toEqual(['$2.29']);
    expect(layout.medians.map(({ words }) => words)).toEqual(['1× = $0.86']);
    expect(figures(laidOut(sessions([cost, calls]), true))[0]).toEqual(['1.4×', '3']);
  });
});

describe('A row’s name', () => {
  const TIMED = answerOf(
    [COST],
    [
      row('c1', 'Tidy the ride notes', [1.178595], { at: '2026-11-07T08:52:00Z' }),
      row('c2', 'Explore · Find where the jars are counted', [0.01271], { at: '2026-07-14T11:00:00Z' }),
      row('c3', 'Project chat', [0.247675], { at: '2025-12-31T22:30:00Z' }),
    ],
  );

  test('has its time on a second line, the rows higher for it, where the By’s values have one', () => {
    const timed = laidOut(TIMED);

    expect(timed.rows.map(({ label }) => label)).toEqual(['Tidy the ride notes', 'Explore · Find where the jars are counted', 'Project chat']);
    expect(timed.rows.map(({ at }) => at)).toEqual(['7 Nov 09:52', '14 Jul 13:00', '31 Dec 2025 23:30']);
    for (const { first, second, y } of timed.rows) {
      expect(second).toBeGreaterThan(first);
      expect(second).toBeLessThan(y + timed.rowHeight);
    }

    const plain = laidOut(answerOf([COST], [row('p1', 'Bikes', [1.178595]), row('p2', 'Recipes', [1.10668])]));
    expect(plain.rows.map(({ at }) => at)).toEqual([null, null]);
    expect(plain.rowHeight).toBeLessThan(timed.rowHeight);
  });

  test('has its time in the zone the answer names, whatever the browser’s', () => {
    vi.stubEnv('TZ', 'Pacific/Auckland');
    expect(Intl.DateTimeFormat().resolvedOptions().timeZone).toBe('Pacific/Auckland');

    expect(laidOut(TIMED).rows[0].at).toBe('7 Nov 09:52');
    expect(laidOut({ ...TIMED, zone: 'America/New_York' }).rows[0].at).toBe('7 Nov 03:52');
  });
});
