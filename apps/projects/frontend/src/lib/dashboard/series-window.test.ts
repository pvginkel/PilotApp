/**
 * A series' window (F164.5): where a window of the state's lies on its line and which one a stretch of
 * it comes to, whole points, two at the least, inside the axis; what of the series a window holds, its
 * bands, its outliers and its items' dots by their places in it, the scale fitted to them, nothing else
 * changed; the axes with no window; and the words of what is in view and of a drag that zooms.
 */

import { stopClock } from 'pilot-ui/testing/clock';
import { beforeEach, describe, expect, test } from 'vitest';
import { layOutSeries } from '@/lib/dashboard/series-layout';
import { inWindow, seriesLine } from '@/lib/dashboard/series-window';
import { readState, writeState } from '@/lib/dashboard/state';
import type { Span } from '@/lib/dashboard/window';
import type { Words } from '@/lib/dashboard/describe';
import { day, drawing, item, layOut, ordered, panel, point, quartiles, series, week, WORDS } from '@/testing/dashboard-series';

// The fixtures' year: a time's words leave the year off only where it is the current one.
beforeEach(() => stopClock('2026-12-01T12:00:00Z'));

const COST = [panel('cost.sum')];

/** The days from the 10th to the 17th of November 2026, a dollar more each. */
const DAYS = series('day', COST, Array.from({ length: 8 }, (_, index) => day(10 + index, [index + 1])));

/** Six sessions, an hour apart but the last two, which are a tenth of a second apart. */
const SESSIONS = series(
  'session_start',
  COST,
  ['10:00:00Z', '11:00:00Z', '12:00:00Z', '13:00:00Z', '14:00:00Z', '14:00:00.100Z'].map((at) => ordered(`2026-11-12T${at}`, [1])),
);

const NOUNS = {
  ...WORDS,
  dimensions: { part: 'dimensions', dimensions: [{ key: 'session_start', base: 'psession' }, { key: 'psession', one: 'Pilot session', many: 'Pilot sessions' }] },
} as unknown as Pick<Words, 'dimensions' | 'time'>;

const seconds = (at: string) => Date.parse(at) / 1000;

const keys = (answer: { points: { key: string | number | null }[] }) => answer.points.map(({ key }) => key);

describe('A window on a series’ line', () => {
  const line = seriesLine(DAYS, NOUNS)!;

  test('holds the points whose middle it takes in, a point one long, the first from 0', () => {
    expect([line.whole, line.least]).toEqual([[0, 8], 2]);
    expect(line.spanOf(null)).toEqual([0, 8]);
    const middle = (of: number) => seconds(`2026-11-${of}T11:00:00Z`);
    expect(line.spanOf([middle(12), middle(14)])).toEqual([2, 5]);
    expect(line.spanOf([middle(12) + 1, middle(14) - 1])).toEqual([3, 4]);
    // One that holds none draws them all.
    expect(line.spanOf([1, 2])).toEqual([0, 8]);
  });

  test('is from where its first day starts to where its last ends, whole seconds; the whole axis none', () => {
    expect(line.zoomOf([2, 5])).toEqual([seconds('2026-11-11T23:00:00Z'), seconds('2026-11-14T23:00:00Z')]);
    expect(line.zoomOf([0, 8])).toBeNull();
    for (const span of [[0, 2], [3, 6], [6, 8]] as Span[]) expect(line.spanOf(line.zoomOf(span))).toEqual(span);
  });

  test('comes to whole points, as many as it is long, two at the least, inside the axis', () => {
    const to = (span: Span) => line.spanOf(line.zoomOf(span));
    expect(to([2.4, 5.4])).toEqual([2, 5]);
    // As many wherever it stands between two points.
    expect([2.2, 2.4, 2.6, 2.8].map((from) => to([from, from + 3.3])).map(([from, end]) => end - from)).toEqual([3, 3, 3, 3]);
    expect(to([4, 4.5])).toEqual([4, 6]);
    expect(to([7.4, 8])).toEqual([6, 8]);
    expect(seriesLine(series('day', COST, [day(12, [1])]), NOUNS)!.least).toBe(1);
  });

  test('in order ends halfway to the points beside it, finer than a second where a second holds others', () => {
    const order = seriesLine(SESSIONS, NOUNS)!;
    expect(order.zoomOf([1, 3])).toEqual([seconds('2026-11-12T10:30:00Z'), seconds('2026-11-12T12:30:00Z')]);
    // The first is its own start, the last its own end.
    expect(order.zoomOf([0, 2])![0]).toBe(seconds('2026-11-12T10:00:00Z'));
    const close = order.zoomOf([3, 5])!;
    expect(close[1]).toBeCloseTo(seconds('2026-11-12T14:00:00Z') + 0.05, 4);
    expect(order.spanOf(close)).toEqual([3, 5]);
    // The address holds it as it is.
    const written = `t=all&by=psession&p=order&m=cost.sum&col=none&z=${close.join(',')}`;
    expect(writeState(readState(written))).toBe(written);
  });

  test('in order holds every point of a moment that its first and its last both stand among, and is none where all the points are of it', () => {
    const at = (...hours: number[]) => seriesLine(series('session_start', COST, hours.map((hour) => ordered(`2026-11-12T${hour}:00:00.250Z`, [1]))), NOUNS)!;
    const among = at(10, 12, 12, 12, 12, 13);
    expect(among.spanOf(among.zoomOf([2, 4]))).toEqual([1, 5]);
    expect(among.zoomOf([2, 4])).toEqual(among.zoomOf([1, 5]));
    const ahead = at(12, 12, 12, 13);
    expect(ahead.spanOf(ahead.zoomOf([0, 2]))).toEqual([0, 3]);
    expect(at(12, 12, 12, 12).zoomOf([1, 3])).toBeNull();
  });

  test('is on no weekday’s or hour’s axis, whose values come round again, nor on one with no point', () => {
    const cycle = series('weekday', COST, [point(1, [1], { label: 'Mon' }), point(4, [2], { label: 'Thu' })]);
    expect(seriesLine(cycle, NOUNS)).toBeNull();
    expect(inWindow(cycle, [0, 1])).toBe(cycle);
    expect(seriesLine(series('day', COST, []), NOUNS)).toBeNull();
  });

  test('says its first and its last point and how many of them it holds, and what a drag would zoom into', () => {
    const words = (from: number, to: number) => line.words(line.zoomOf([from, to]));
    expect(words(0, 8)).toBe('Tue 10 Nov → Tue 17 Nov · 8 days');
    expect(words(2, 5)).toBe('Thu 12 Nov → Sat 14 Nov · 3 of 8 days (zoomed)');
    expect(line.brushed(line.zoomOf([2, 5]), line.zoomOf([1, 6]))).toEqual([
      { kind: 'head', words: 'Zoom into Thu 12 Nov → Sat 14 Nov' },
      { kind: 'note', words: '3 of the 5 days in view' },
    ]);
    const weeks = (count: number) => seriesLine(series('qweek', COST, [week(5, [1]), week(12, [1]), week(19, [1])].slice(0, count)), NOUNS)!.words(null);
    expect([1, 3].map(weeks)).toEqual(['Week 45 · 1 week', 'Week 45 → Week 47 · 3 weeks']);
    const order = seriesLine(SESSIONS, NOUNS)!;
    expect(order.words(order.zoomOf([1, 3]))).toBe('12 Nov 12:00 → 12 Nov 13:00 · 2 of 6 Pilot sessions (zoomed)');
  });
});

describe('A series in a window', () => {
  const window = (from: number, to: number) => seriesLine(DAYS, NOUNS)!.zoomOf([from, to]);

  test('is the points it holds, each panel’s band and outliers by their places among them, its scale fitted to them; the medians, the totals and how many there are in all stay', () => {
    const band = [null, null, [1, 2, 3], [2, 3, 4], [3, 4, 5], [4, 5, 6], [5, 6, 7], [6, 7, 8]].map((each) => (each === null ? null : quartiles(each as [number, number, number])));
    const answer = { ...DAYS, measures: [panel('cost.sum', { band, before: 1, outliers: [0, 3, 7], median: 2 })], total_points: 40 };

    const view = inWindow(answer, window(3, 6));

    expect(keys(view)).toEqual(['2026-11-13', '2026-11-14', '2026-11-15']);
    expect(view.measures[0].band).toEqual(band.slice(3, 6));
    expect(view.measures[0].outliers).toEqual([0]);
    // The band had read the one before the first point and the three out of view before the first in it.
    expect(view.measures[0].before).toBe(4);
    expect([view.measures[0].median, view.total_points, view.all]).toEqual([2, 40, answer.all]);
    const top = (series: typeof answer) => layOut(series).panels[0].scale.at(-1)!.words;
    expect([top(answer), top(view)]).toEqual(['$8.00', '$6.00']);
    expect(inWindow(answer, null)).toBe(answer);
  });

  test('has the items of the points it holds, each in its point’s place, the band and the outliers by the items', () => {
    const dots = [item(0, 1), item(2, 2), item(2, 3), item(3, 4), item(6, 5)];
    const band = dots.map((_, at) => (at === 0 ? null : quartiles([at, at, at])));
    const answer = { ...DAYS, roll: { read: 2, before: 1 }, measures: [panel('cost.median.pturn', { kind: 'items', dots, total_dots: 5, band, outliers: [1, 3, 4] })] };

    const view = inWindow(answer, window(2, 5)).measures[0];

    expect(view.dots!.map(({ point, value }) => [point, value])).toEqual([[0, 2], [0, 3], [1, 4]]);
    expect(view.band).toEqual(band.slice(1, 4));
    expect(view.outliers).toEqual([0, 2]);
    expect([view.before, view.total_dots]).toEqual([1, 5]);
  });

  test('reads no more ahead of it than its band does, a point with no figure no value of it', () => {
    const points = DAYS.points.map((each, index) => (index === 1 ? { ...each, values: [null] } : each));
    const answer = { ...DAYS, points, roll: { read: 2, before: 3 }, measures: [panel('cost.sum', { band: points.map(() => quartiles([1, 2, 3])) })] };
    expect([window(2, 4), window(3, 5), window(5, 8)].map((zoom) => inWindow(answer, zoom).measures[0].before)).toEqual([1, 2, 3]);
  });

  test('draws its dots by themselves where those in view are 200 at the most', () => {
    const dots = Array.from({ length: 240 }, (_, index) => item(index % 8, 1));
    const answer = { ...DAYS, measures: [panel('cost.median.pturn', { kind: 'items', dots, total_dots: 240 })] };
    expect([answer, inWindow(answer, window(0, 6))].map((series) => drawing(series).dots)).toEqual(['out', 'all']);
  });

  test('hatches the running quota week from the window’s start where that lies in it, and none in a window before it', () => {
    const days = series('day', COST, Array.from({ length: 8 }, (_, index) => day(16 + index, [1])));
    const line = seriesLine(days, NOUNS)!;
    // The week runs from Thursday the 19th at eleven; it is the 22nd.
    const running = (from: number, to: number) => layOutSeries(inWindow(days, line.zoomOf([from, to])), { width: 392, measure: (text) => text.length * 5, words: WORDS, now: new Date('2026-11-22T22:00:00Z'), draws: drawing(days), events: null, markers: null, eventKinds: null, relative: false, focus: null }).running;
    expect(running(0, 8)!.x).toBeGreaterThan(74 + 3 * 37.5);
    expect(running(5, 8)).toMatchObject({ x: 74, width: 300 });
    expect(running(0, 3)).toBeNull();
  });
});
