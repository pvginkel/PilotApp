/**
 * What the pointer reads off the rows (F164.3): which row and which column a spot is in; the crosshair at
 * the same place on every column's scale, each line's amount kept in its column; and the panel's lines,
 * over a label, a row and the All row, under Relative too.
 */

import { stopClock } from 'pilot-ui/testing/clock';
import { beforeEach, describe, expect, test } from 'vitest';
import { layOut } from '@/lib/dashboard/rows-layout';
import { rowsCross, rowsTip, rowsUnder } from '@/lib/dashboard/rows-pointer';
import { answerOf, row } from '@/testing/dashboard';
import { colored, panel } from '@/testing/dashboard-series';
import { said } from '@/testing/tip-lines';

// The fixtures' year: a time's words leave the year off only where it is the current one.
beforeEach(() => stopClock('2026-12-01T12:00:00Z'));

const measure = (text: string) => text.length * 5;

describe('Over the rows', () => {
  const answer = answerOf(
    [panel('cost.sum', { median: 4, stacks: true }), panel('calls.count', { format: 'count', aggregate: 'count', median: 5 })],
    [
      row('Recipes', 'Recipes', [8, 10], { n: [3, 10], split: [[6, 2], null], marks: [2, 5], marked: true }),
      row('Bikes', 'Bikes', [2, null], { n: [1, 0], split: [[2, 0], null], at: '2026-11-12T08:52:00Z' }),
    ],
    { color: colored(0, 3), all: { values: [20, 30], n: [9, 30], split: null, marks: [5, null] } },
  );
  const names = ['Cost', 'Calls'];
  const chart = (relative = false) => layOut(answer, { width: 1000, relative, all: false, measure, names, ringOf: () => null });
  const tip = (x: number, y: number, relative = false) => {
    const layout = chart(relative);
    const hit = rowsUnder(layout, { x, y });
    return hit === null ? null : said(rowsTip(answer, layout, hit, names, 'All time'));
  };
  const { top, rowHeight, scales, bottom, all } = chart();
  const second = top + rowHeight + 5;

  test('a spot is in a row, and in a column from 6 px before its bars, the label’s place at the rows’ left; none between the All row and the rows, nor under them', () => {
    const under = (x: number, y: number) => rowsUnder(chart(), { x, y });
    expect(under(100, top + 1)).toEqual({ row: 0, column: null, label: true });
    expect(under(scales[0].x - 6, second)).toEqual({ row: 1, column: 0, label: false });
    expect(under(scales[0].x - 7, second)).toEqual({ row: 1, column: null, label: false });
    expect(under(scales[1].x + 10, second)).toEqual({ row: 1, column: 1, label: false });
    expect(under(100, all.y + 5)).toEqual({ row: 'all', column: null, label: false });
    expect(under(100, top - 1)).toBeNull();
    expect(under(100, bottom)).toBeNull();
  });

  test('its crosshair stands at the same place on every column’s scale, the one under the pointer apart, each with the amount there, whole where it counts, inside its column; none off the bars', () => {
    const cross = (part: number, relative = false) => rowsCross(chart(relative), { x: scales[1].x + part * scales[1].bar, y: second }, measure);
    const half = cross(0.5);
    expect(half.map(({ x }) => x)).toEqual(scales.map((scale) => scale.x + scale.bar / 2));
    expect(half.map(({ on, label }) => [on, label!.words])).toEqual([
      [false, '$4.00'],
      [true, '5'],
    ]);
    expect(half.map(({ top: from, bottom: to, label }) => [from, to, label!.y])).toEqual(Array(2).fill([top, bottom, bottom + 13]));
    expect(cross(0.25).map(({ label }) => label!.words)).toEqual(['$2.00', '3']);
    // At the scale's start the words stand right of the column's rule, not centred on the line.
    expect(cross(0)[0].label!.x).toBe(scales[0].x - 2 + measure('$0.00') / 2);
    // Under Relative the columns share one scale, twice the median at its end.
    expect(cross(1, true).map(({ label }) => label!.words)).toEqual(['2.0×', '2.0×']);

    expect(rowsCross(chart(), { x: scales[1].x + scales[1].bar + 1, y: second }, measure)).toEqual([]);
    expect(rowsCross(chart(), { x: scales[1].x, y: top - 1 }, measure)).toEqual([]);
  });

  test('its panel has every measure’s figure, its multiple of the median and its n, the column’s own apart, the part a mark holds, and the color’s split', () => {
    expect(tip(scales[0].x + 5, top + 5)).toEqual([
      '◇ Recipes',
      '> Cost: $8.00 · 2.0× · n 3',
      '- ◇ marked: $2.00 · 25%',
      'Calls: 10 · 2.0× · n 10',
      '- ◇ marked: 5 · 50%',
      '# Cost, by Source',
      'Source 0: $6.00 · 75% var(--series-0)',
      '3 others: $2.00 · 25% var(--series-other)',
    ]);
    // A column with no split, a row of one value of the color, and a measure with no figure there.
    expect(tip(scales[1].x + 5, top + 5)!.slice(3)).toEqual(['> Calls: 10 · 2.0× · n 10', '- ◇ marked: 5 · 50%']);
    expect(tip(scales[0].x + 5, second)).toEqual(['Bikes — 12 Nov 09:52', '> Cost: $2.00 · 0.50× · n 1', 'Calls: – · n 0']);
  });

  test('its panel over a label has the By and the whole name, over the All row its figures; under Relative the split reads in multiples', () => {
    expect(tip(20, second)).toEqual(['Project · Bikes — 12 Nov 09:52']);
    expect(tip(20, all.y + 5)).toEqual(['All — All time', 'Cost: $20.00 · n 9', '- ◇ marked: $5.00 · 25%', 'Calls: 30 · n 30']);
    expect(tip(scales[0].x + 5, top + 5, true)!.slice(-3)).toEqual(['# Cost, by Source', 'Source 0: 1.5× · 75% var(--series-0)', '3 others: 0.50× · 25% var(--series-other)']);
  });
});
