/**
 * The rules of what a series offers in Options and of its markers (F164.2, F164.3), held with no page,
 * the modules being pure. The markers: each at its moment on the axis, a version first seen and a
 * change of a role's configuration, in the catalogue's words; its label on the first of two lines where
 * it meets no other, the running week's words among them, at its line's left where its right runs off
 * the chart, else left out with its line kept; the kinds the state names alone; those of a window, in
 * order too, where a moment stands at the first point no earlier; and the pointer's panel, which names a
 * point's first six. Options: which parts the points in view cannot draw, and why; what the automatic
 * choice of the dots chose; the kinds of marker the series has, each with its count in view; and the
 * kinds shown once one is turned over. No browser, no backend.
 */

import { expect, test } from '@playwright/test';
import type { Series } from '@/lib/dashboard/series-layout';
import type { MarkerMark } from '@/lib/dashboard/series-markers';
import { dotsChosen, markersOf, turnedOver, undrawable } from '@/lib/dashboard/series-options';
import { markerLines } from '@/lib/dashboard/series-pointer';
import { inWindow } from '@/lib/dashboard/series-window';
import { day, item, layOut, ordered, panel, point, quartiles, ratio, series, shift, version, week, WORDS, type Draw } from '../support/dashboard-series';

const COST = [panel('cost.sum')];

const DRAW: Draw = { dots: null, cols: true, med: true, band: true };

/** Quota weeks 45 and 46, 100 px each unless the chart is wider. */
const weeks = (...markers: Series['markers']) => series('qweek', COST, [week(5, [1]), week(12, [1])], { markers });

/** The lines of the labels, the lower and the upper, by their baselines. */
const LOWER = 24;
const UPPER = 14;

const labels = (markers: readonly MarkerMark[]) => markers.map(({ label }) => label && [label.words, label.y]);

test.describe('A marker', () => {
  test('stands at its moment in its point, over time by how much of it has passed, on no axis whose values come round again', () => {
    const { markers, bottom } = layOut(weeks(version('2026-11-15T22:00:00Z', '1.2'), version('2026-11-05T10:00:00Z', '1.1')), { width: 492 });
    // The earliest first: at the first week's start, and halfway through the second.
    expect(markers.map(({ x, point: at }) => [x, at])).toEqual([[74, 0], [374, 1]]);
    expect(bottom).toBeGreaterThan(markers[0].top);

    const cycle = series('weekday', COST, [point(1, [1]), point(4, [2])], { markers: [version('2026-11-12T10:00:00Z', '1.1')] });
    expect(layOut(cycle).markers).toEqual([]);
  });

  test('stands between two days with a day of no work between them at the start of the later one, and in order at the first point no earlier', () => {
    const days = series('day', COST, [day(10, [1]), day(13, [1])], { markers: [version('2026-11-12T10:00:00Z', '1.1')] });
    expect(layOut(days, { width: 492 }).markers).toMatchObject([{ x: 274, point: 1 }]);
    const order = series('session_start', COST, ['10', '11', '12'].map((hour) => ordered(`2026-11-12T${hour}:00:00Z`, [1])), { markers: [version('2026-11-12T10:30:00Z', '1.1'), version('2026-11-12T12:00:00Z', '1.2')] });
    expect(layOut(order).markers.map(({ x, point: at }) => [x, at])).toEqual([[174, 1], [274, 2]]);
  });

  test('says in the catalogue’s words what was first seen after what, or which role ran on what after what, its model in short on the label alone', () => {
    const [first, second] = layOut(weeks(version('2026-11-05T10:00:00Z', '1.1'), shift('2026-11-12T10:00:00Z', 'cook', 'claude-opus-5-5')), { width: 800 }).markers;
    expect([first.shift, second.shift]).toEqual([false, true]);
    expect(first.label!.words).toBe('Oven version 1.1');
    expect(first.words).toBe('Oven version 1.1, first seen 5 Nov 11:00 (the one before it: 1.0)');
    // Another ran with no effort written.
    expect(second.label!.words).toBe('cook: opus-4-5 → opus-5-5 high');
    expect(second.words).toBe('cook: claude-opus-4-5 → claude-opus-5-5 high, from 12 Nov 11:00');
  });

  test('has its label on the first of two lines where it meets no other; one that fits on neither is left out, its line kept to the plot’s top', () => {
    // On a text of 5 px a letter a label is 80 px long, and a day 57 px of the axis.
    const at = ['06', '07', '08', '09'].map((of, index) => version(`2026-11-${of}T10:00:00Z`, `1.${index + 1}`));
    const { markers, top } = layOut(weeks(...at), { width: 892 });
    expect(labels(markers)).toEqual([['Oven version 1.1', LOWER], ['Oven version 1.2', UPPER], ['Oven version 1.3', LOWER], ['Oven version 1.4', UPPER]]);
    // Each line begins under its label.
    expect(markers.map((marker) => marker.top)).toEqual([LOWER + 2, UPPER + 2, LOWER + 2, UPPER + 2]);

    const close = layOut(weeks(...at), { width: 492 }).markers;
    expect(labels(close)).toEqual([['Oven version 1.1', LOWER], ['Oven version 1.2', UPPER], null, null]);
    expect(close[2].top).toBe(top);
    expect(close.map(({ x }) => Math.round(x))).toEqual([103, 131, 160, 188]);
  });

  test('has its label at its line’s left where its right runs off the chart, cut to 260 px, and none where neither side holds it', () => {
    const late = (width: number) => layOut(weeks(version('2026-11-18T10:00:00Z', '1.1')), { width }).markers[0];
    const { x, label } = late(492);
    expect(label).toEqual({ x: x - 3, y: LOWER, words: 'Oven version 1.1', end: true });
    expect(late(1200).label!.end).toBe(false);

    const role = 'the one who tends the oven and the pans';
    const long = (at: string) => layOut(weeks(shift(at, role, 'claude-opus-5-5')), { width: 320 }).markers[0];
    // 260 px from the plot's left would run off the chart's right, and so off its left.
    expect(long('2026-11-05T10:00:00Z').label).toBeNull();
    expect(layOut(weeks(shift('2026-11-05T10:00:00Z', role, 'claude-opus-5-5')), { width: 800 }).markers[0].label!.words).toMatch(/^the one who tends the oven and the pans: .*…$/);
  });

  test('leaves the running week’s words the upper line', () => {
    const running = series('qweek', COST, [week(12, [1]), week(19, [1])], { markers: ['20', '20', '20'].map((of, index) => version(`2026-11-${of}T1${index}:00:00Z`, `1.${index + 1}`)) });
    const layout = layOut(running, { width: 892 });
    expect(layout.running!.words).toBe('Week 47 · 50% elapsed');
    // The second meets the first below and the week's words above.
    expect(labels(layout.markers)).toEqual([['Oven version 1.1', LOWER], null, null]);
  });

  test('is drawn where the state names its kind, or names none', () => {
    const answer = weeks(version('2026-11-05T10:00:00Z', '1.1'), shift('2026-11-12T10:00:00Z', 'cook', 'claude-opus-5-5'));
    const shown = (markers: readonly string[] | null) => layOut(answer, { markers }).markers.map((marker) => marker.shift);
    expect([shown(null), shown(['model']), shown(['oven_version']), shown([])]).toEqual([[false, true], [true], [false], []]);
  });
});

test.describe('The markers of a window', () => {
  const days = series('day', COST, [10, 11, 12, 15, 16].map((of) => day(of, [1])), { markers: ['11', '14', '15', '16'].map((of) => version(`2026-11-${of}T10:00:00Z`, of)) });
  const seconds = (at: string) => Date.parse(at) / 1000;
  const values = (answer: Series) => answer.markers.map((marker) => 'value' in marker && marker.value);

  test('are those in its points: over time none before its first starts', () => {
    // From the 15th on; the 14th, a day of no work, is before it.
    const view = inWindow(days, [seconds('2026-11-14T23:00:00Z'), seconds('2026-11-16T23:00:00Z')]);
    expect(values(view)).toEqual(['15', '16']);
    expect(layOut(view).markers.map((marker) => marker.point)).toEqual([0, 1]);
    expect(values(inWindow(days, null))).toEqual(['11', '14', '15', '16']);
  });

  test('in order are none no later than the point out of view before it, whose moment stands there', () => {
    const at = (time: string) => `2026-11-12T${time}:00Z`;
    const order = series('session_start', COST, ['10:00', '11:00', '12:00', '13:00'].map((time) => ordered(at(time), [1])), {
      markers: ['10:30', '11:00', '11:30', '12:30'].map((time) => version(at(time), time)),
    });
    const view = inWindow(order, [seconds(at('11:30')), seconds(at('12:30'))]);
    expect(view.points).toHaveLength(1);
    expect(values(view)).toEqual(['11:30']);
    expect(layOut(view).markers.map((marker) => marker.point)).toEqual([0]);
  });
});

test.describe('The pointer’s panel', () => {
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

test.describe('Options offers a series', () => {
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
