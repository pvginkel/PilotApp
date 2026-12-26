/**
 * What a series offers in Options (F164.2): which parts the points in view cannot draw, and why; what the
 * automatic choice of the dots chose; the kinds of marker the series has, each with its count in view; and
 * the kinds shown once one is turned over.
 */

import { describe, expect, test } from 'vitest';
import type { Series } from '@/lib/dashboard/series-layout';
import { dotsChosen, markersOf, turnedOver, undrawable } from '@/lib/dashboard/series-options';
import { item, panel, quartiles, ratio, series, shift, version, week, WORDS, type Draw } from '@/testing/dashboard-series';

const COST = [panel('cost.sum')];

const DRAW: Draw = { dots: null, cols: true, med: true, band: true };

/** Quota weeks 45 and 46. */
const weeks = (...markers: Series['markers']) => series('qweek', COST, [week(5, [1]), week(12, [1])], { markers });

describe('Options offers a series', () => {
  const draws = (answer: Series, draw: Partial<Draw> = {}) => {
    const why = undrawable(answer, { ...DRAW, ...draw });
    return (['cols', 'dots', 'med', 'band'] as const).filter((part) => why[part] === null);
  };
  const two = [week(5, [1]), week(12, [2])];

  test('the parts it can draw: columns where a measure sums, dots where one does not or the columns are off, a median where a panel has one, a band where one draws', () => {
    expect(draws(series('qweek', [panel('cost.sum')], two))).toEqual(['cols']);
    expect(draws(series('qweek', [panel('cost.sum')], two), { cols: false })).toEqual(['cols', 'dots']);
    expect(draws(series('qweek', [ratio('r:overhead', { median: 1 })], two))).toEqual(['dots', 'med']);
    const band = [null, quartiles([1, 2, 3])];
    expect(draws(series('qweek', [panel('cost.sum'), ratio('r:overhead', { band })], two))).toEqual(['cols', 'dots', 'med', 'band']);
    expect(draws(series('qweek', [panel('cost.sum', { median: 1 })], []))).toEqual([]);
  });

  test('why it has no band: none of its panels has one, or too few items for its length', () => {
    const why = (band: null[] | null) => undrawable(series('qweek', [ratio('r:overhead', { band })], two), DRAW).band;
    expect(why(null)).toBe('No panel here has a band');
    expect(why([null, null])).toBe('Too few items here for the band’s length');
  });

  test('what the automatic choice of the dots chose, of those in view, and none once they are picked', () => {
    const items = (count: number) => series('qweek', [panel('cost.median.pturn', { kind: 'items', dots: Array.from({ length: count }, (_, index) => item(index % 2, 1)), total_dots: count })], two);
    expect([1, 200, 201].map((count) => dotsChosen(items(count), DRAW))).toEqual([
      'Automatic: 1 dot in view, so every one',
      'Automatic: 200 dots in view, so every one',
      'Automatic: 201 dots in view, more than 200, so the outliers alone',
    ]);
    expect(dotsChosen(items(1), { ...DRAW, dots: 'all' })).toBeNull();
  });

  test('the kinds of marker it has, in the catalogue’s order and words, each counted in view, one with none there too', () => {
    const answer = weeks(shift('2026-11-13T10:00:00Z', 'cook', 'claude-opus-5-5'), version('2026-11-06T10:00:00Z', '1.1'), version('2026-11-14T10:00:00Z', '1.2'));
    const counts = (view: Series) => markersOf(answer, view, WORDS).map(({ label, count }) => [label, count]);
    expect(counts(answer)).toEqual([['Oven version', 2], ['Model and effort', 1]]);
    expect(counts({ ...answer, points: answer.points.slice(0, 1) })).toEqual([['Oven version', 1], ['Model and effort', 0]]);
    expect(markersOf(answer, answer, { dimensions: undefined })).toEqual([]);
  });

  test('a kind turned over: off, every other kind of the catalogue’s; the last one off, none; all on again, no choice', () => {
    expect(turnedOver(null, 'model', WORDS)).toEqual(['oven_version', 'pan_version']);
    expect(turnedOver(['oven_version'], 'oven_version', WORDS)).toEqual([]);
    expect(turnedOver([], 'model', WORDS)).toEqual(['model']);
    expect(turnedOver(['oven_version', 'pan_version'], 'model', WORDS)).toBeNull();
  });
});
