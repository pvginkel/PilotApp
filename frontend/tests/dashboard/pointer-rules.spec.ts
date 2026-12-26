/**
 * What follows the pointer over a chart (F164.3), held with no page, the modules being pure. Its
 * panel stands at the pointer's right and under it, at its left where the right has no room, inside
 * the window, and never over the pointer. On the rows: which row and which column a spot is in; the
 * crosshair at the same place on every column's scale, each line's amount kept in its column; and
 * the panel's lines, over a label, a row and the All row, under Relative too. On a series: the point
 * whose place a spot is in, and the dot it is on, the point's own or the nearest item's; and the
 * panel's lines, the point named, each measure's figure, the item, what a click does. No browser, no
 * backend.
 */

import { expect, test } from '@playwright/test';
import { tipSpot, type TipLine } from '@/lib/dashboard/pointer';
import { layOut as layOutRows, type Rows } from '@/lib/dashboard/rows-layout';
import { rowsCross, rowsTip, rowsUnder } from '@/lib/dashboard/rows-pointer';
import type { Series } from '@/lib/dashboard/series-layout';
import { itemUnder, seriesCross, seriesTip, seriesUnder } from '@/lib/dashboard/series-pointer';
import { colored, day, item, layOut, ordered, panel, point, quartiles, ratio, series, week, WORDS, type Panel } from '../support/dashboard-series';

const measure = (text: string) => text.length * 5;

/** The panel's lines as text: a head as it is, an inner one after `#`, a figure "name: words", after `>` the one the pointer is on and `-` one of the line above it, its hue after it. */
const said = (lines: readonly TipLine[]) =>
  lines.map((line) => {
    switch (line.kind) {
      case 'head':
        return `${line.inner ? '# ' : ''}${line.words}`;
      case 'figure':
        return `${line.tone === 'on' ? '> ' : line.tone === 'sub' ? '- ' : ''}${line.name}: ${line.words}${line.fill === undefined ? '' : ` ${line.fill}`}`;
      default:
        return line.words;
    }
  });

test.describe('The panel stands', () => {
  const window = { width: 1000, height: 600 };
  const size = { width: 300, height: 100 };

  test('at the pointer’s right and under it, and at its left where the right has no room', () => {
    expect(tipSpot({ x: 200, y: 100 }, size, window)).toEqual({ x: 214, y: 114 });
    // To 8 px from the window's edge.
    expect(tipSpot({ x: 678, y: 100 }, size, window)).toEqual({ x: 692, y: 114 });
    expect(tipSpot({ x: 679, y: 100 }, size, window)).toEqual({ x: 365, y: 114 });
  });

  test('no lower than the window’s foot, beside the pointer; and with room at neither side over it there', () => {
    expect(tipSpot({ x: 200, y: 590 }, size, window)).toEqual({ x: 214, y: 492 });
    const phone = { width: 340, height: 600 };
    expect(tipSpot({ x: 170, y: 100 }, size, phone)).toEqual({ x: 8, y: 114 });
    expect(tipSpot({ x: 170, y: 590 }, size, phone)).toEqual({ x: 8, y: 476 });
  });
});

type Row = Rows['rows'][number];
type Measured = Rows['measures'][number];

const row = (key: string, values: (number | null)[], more: Partial<Row> = {}): Row => ({
  ...point(key, values),
  label: key,
  ...more,
});

const measured = (key: string, more: Partial<Panel> = {}): Measured => panel(key, more);

function rowsOf(measures: Measured[], rows: Row[], more: Partial<Rows> = {}): Rows {
  return {
    address: '#dash/t=all',
    look: [],
    notes: [],
    zone: 'Europe/Amsterdam',
    window: null,
    by: { key: 'project', label: 'Project', group: 'part' },
    measures,
    color: null,
    all: { values: measures.map(() => 20), n: measures.map(() => 9), split: null, marks: null },
    rows,
    sort: { direction: 'desc', column: measures[0].key },
    total_rows: rows.length,
    ...more,
  } as Rows;
}

test.describe('Over the rows', () => {
  const answer = rowsOf(
    [measured('cost.sum', { median: 4, stacks: true }), measured('calls.count', { format: 'count', aggregate: 'count', median: 5 })],
    [
      row('Recipes', [8, 10], { n: [3, 10], split: [[6, 2], null], marks: [2, 5], marked: true }),
      row('Bikes', [2, null], { n: [1, 0], split: [[2, 0], null], at: '2026-11-12T08:52:00Z' }),
    ],
    { color: colored(0, 3), all: { values: [20, 30], n: [9, 30], split: null, marks: [5, null] } },
  );
  const names = ['Cost', 'Calls'];
  const chart = (relative = false) => layOutRows(answer, { width: 1000, relative, all: false, measure, names, ringOf: () => null });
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

test.describe('Over a series', () => {
  const overhead = ratio('r:overhead', { label: 'Overhead ratio', median: 0.2 });
  const turns = panel('cost.median.pturn', {
    label: 'Cost',
    kind: 'items',
    aggregate: 'median',
    grain: 'pturn',
    median: 2,
    dots: [item(0, 2, { label: 'Turn 1 · brief', next: 'conversation' }), item(0, 8, { label: null, next: null }), item(1, 4, { next: 'conversation' })],
    band: [null, null, quartiles([1, 2, 3])],
  });
  const weeks = series('qweek', [overhead, turns], [week(5, [0.4, 5], { color: 1, n: [4, 2], marked: true, marks: [null, 1] }), week(12, [null, 4])], { color: colored(0, 0) });
  const names = ['Overhead ratio', 'Cost per Pilot turn (median)'];
  // Each point 200 px wide, from 74 px on.
  const chart = layOut(weeks, { width: 492 });
  const [ratios, items] = chart.panels;
  const under = (x: number, y: number) => seriesUnder(chart, weeks.points.length, { x, y });
  const tip = (answer: Series, at: number, drills = true) => said(seriesTip(answer, { point: at, dot: null }, names, WORDS, [], drills));

  test('a spot is in the place of a point, the ends’ past them, and on the point’s own dot in a panel of points, whichever side of it', () => {
    expect(under(75, ratios.top + 200)).toEqual({ point: 0, dot: { panel: 0, at: 0, x: 174, y: expect.closeTo(ratios.scale[2].y, 1), fill: 'var(--series-1)' } });
    // The second week has no ratio.
    expect(under(274, ratios.top + 5)).toEqual({ point: 1, dot: null });
    expect([under(0, ratios.top).point, under(5000, ratios.top).point]).toEqual([0, 1]);
    // Between two panels, on neither.
    expect(under(75, ratios.top + ratios.height + 10).dot).toBeNull();
    expect(seriesCross(chart, under(280, ratios.top))).toEqual([{ x: 374, top: chart.top, bottom: chart.bottom, on: true, label: null }]);
  });

  test('a panel of items has the nearest dot drawn within 9 px', () => {
    const [first, second] = items.places;
    expect(under(first.x + 5, first.y - 5).dot).toEqual({ panel: 1, ...first });
    expect(under(second.x - 8, second.y).dot).toEqual({ panel: 1, ...second });
    expect(under(second.x - 9, second.y).dot).toBeNull();
    expect(itemUnder(weeks, under(second.x, second.y))).toEqual(weeks.measures[1].dots![1]);
    expect(itemUnder(weeks, under(75, ratios.top + 200))).toBeNull();
    // Dots that are not drawn are on no spot.
    const none = layOut(weeks, { width: 492, draw: { dots: 'none' } });
    expect(seriesUnder(none, 2, first).dot).toBeNull();
    // A sum's column has no dot, and with the columns off its point has.
    const cost = series('qweek', [panel('cost.sum')], [week(5, [4])]);
    const dots = (cols: boolean) => {
      const layout = layOut(cost, { draw: { cols } });
      return seriesUnder(layout, 1, { x: 120, y: layout.panels[0].top + 20 }).dot?.at;
    };
    expect([dots(true), dots(false)]).toEqual([undefined, 0]);
  });

  test('its panel names the point, each measure’s figure, its multiple of the median and its n, the part a mark holds, and that a click sets the time to a span of it', () => {
    expect(tip(weeks, 0)).toEqual(['◇ Week 45 · 5 Nov 11:00', 'Overhead ratio: 40% (2.0×) · n 4', 'Cost per Pilot turn (median): $5.00 (2.5×) · n 2', '- ◇ marked: $1.00 · 20%', 'A click sets the time to it']);
    expect(tip(weeks, 1, false)).toEqual(['Week 46 · 12 Nov 11:00', 'Overhead ratio: – · n 1', 'Cost per Pilot turn (median): $4.00 (2.0×) · n 1']);
    const cost = [panel('cost.sum')];
    expect(tip(series('day', cost, [day(12, [1])]), 0)).toEqual(['Thu 12 Nov', 'Overhead ratio: $1.00 · n 1', 'A click sets the time to it']);
    expect(tip(series('weekday', cost, [point(4, [1], { label: 'Thursday' })]), 0)[0]).toBe('Thursday');
    expect(tip(series('hod', cost, [point(9, [1])]), 0)).toEqual(['09:00', 'Overhead ratio: $1.00 · n 1']);
  });

  test('its panel in order has the point’s place on the axis, and the rolling median with its quartiles', () => {
    const sessions = series('session_start', [panel('cost.sum', { band: [null, quartiles([1, 2, 3])] })], [ordered('2026-11-12T09:31:00Z', [1], { label: '#2 Sort the spices' }), ordered('2026-11-13T09:31:00Z', [2])]);
    expect(tip(sessions, 0)).toEqual(['#2 Sort the spices', 'Pilot session, in the order created: 12 Nov 10:31', 'Overhead ratio: $1.00 · n 1']);
    expect(tip(sessions, 1).at(-1)).toBe('- rolling median, IQR: $2.00, $1.00–$3.00');
  });

  test('its panel on an item’s dot has the item, its time and its own figure, and what a click does: it opens the item, or reads a Call’s conversation', () => {
    const on = (at: number) => said(seriesTip(weeks, { point: items.places[at].at === 2 ? 1 : 0, dot: { panel: 1, ...items.places[at] } }, names, WORDS, [], true)).slice(-4);
    expect(on(0).slice(1)).toEqual(['# Turn 1 · brief — 12 Nov 11:00', '> Cost: $2.00 (1.0×)', 'A click opens this item']);
    expect(on(1).slice(1)).toEqual(['# i8 — 12 Nov 11:00', '> Cost: $8.00 (4.0×)', 'A click reads its conversation, at this call']);
    expect(on(2)).toEqual(['# i4 — 12 Nov 11:00', '> Cost: $4.00 (2.0×)', '- rolling median, IQR: $2.00, $1.00–$3.00', 'A click opens this item']);
  });
});
