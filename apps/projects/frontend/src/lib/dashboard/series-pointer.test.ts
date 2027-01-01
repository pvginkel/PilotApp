/**
 * What the pointer reads off a series (F164.3): the point whose place a spot is in, and the dot it is on,
 * the point's own or the nearest item's; and the panel's lines, the point named, each measure's figure,
 * the item, what a click does, and the markers in the point, the first six of them.
 */

import { stopClock } from 'pilot-ui/testing/clock';
import { beforeEach, describe, expect, test } from 'vitest';
import type { Series } from '@/lib/dashboard/series-layout';
import { itemUnder, markerLines, seriesCross, seriesTip, seriesUnder } from '@/lib/dashboard/series-pointer';
import { colored, day, item, layOut, ordered, panel, point, quartiles, ratio, series, version, week, WORDS } from '@/testing/dashboard-series';
import { said } from '@/testing/tip-lines';

// The fixtures' year: a time's words leave the year off only where it is the current one.
beforeEach(() => stopClock('2026-12-01T12:00:00Z'));

describe('Over a series', () => {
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

describe('The pointer’s panel', () => {
  const weeks = (...markers: Series['markers']) => series('qweek', [panel('cost.sum')], [week(5, [1]), week(12, [1])], { markers });
  const lines = (count: number, at = 1) => {
    const markers = Array.from({ length: count }, (_, index) => version(`2026-11-1${4 + (index % 5)}T1${index % 5}:00:00Z`, `1.${index}`));
    return markerLines(layOut(weeks(...markers)), { point: at, dot: null });
  };

  test('names the markers in its point, drawn or left out over the plot, the first six and how many more; none in a point with none', () => {
    expect(lines(1)).toEqual([
      { kind: 'head', words: 'A marker', inner: true },
      { kind: 'marker', words: 'Oven version 1.0, first seen 14 Nov 11:00 (the one before it: 1.0)', shift: false },
    ]);
    expect(lines(1, 0)).toEqual([]);
    expect(lines(6).map(({ kind }) => kind)).toEqual(['head', ...Array(6).fill('marker')]);
    const eight = lines(8);
    expect(eight[0]).toEqual({ kind: 'head', words: '8 markers', inner: true });
    expect(eight.slice(7)).toEqual([{ kind: 'note', words: 'and 2 more' }]);
  });
});
