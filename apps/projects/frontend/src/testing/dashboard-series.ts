/**
 * An invented series as the API answers one: a panel, a point over time or in order, an item's dot, a
 * band, a color, a marker, the answer of them, or that of a view's state, and that of its events; the
 * catalogue's words it is read with; and an answer laid out, on a text measured at 5 px a letter.
 */

import { measureWords, type Words } from '@/lib/dashboard/describe';
import { asked } from '@/lib/dashboard/scope';
import { drawsOf } from '@/lib/dashboard/series-draws';
import type { SeriesEvents, Strip } from '@/lib/dashboard/series-events';
import { layOutSeries, type Series } from '@/lib/dashboard/series-layout';
import { answerKey, measureKey, type ViewState } from '@/lib/dashboard/state';
import { dimension, DIMENSIONS, MEASURES, TIME } from './dashboard';

type Point = Series['points'][number];
export type Panel = Series['measures'][number];
type Color = NonNullable<Series['color']>;
export type Draw = ViewState['draw'];
type Dot = NonNullable<Panel['dots']>[number];
type Marker = Series['markers'][number];

export function panel(key: string, more: Partial<Panel> = {}): Panel {
  return {
    key,
    label: key,
    format: 'usd',
    aggregate: 'sum',
    grain: null,
    median: null,
    over: null,
    refused: null,
    stand_in: null,
    stacks: false,
    kind: 'column',
    outliers: [],
    band: null,
    before: 0,
    dots: null,
    total_dots: null,
    ...more,
  };
}

export const ratio = (key: string, more: Partial<Panel> = {}) => panel(key, { kind: 'point', aggregate: null, format: 'share', ...more });

export function point(key: Point['key'], values: (number | null)[], more: Partial<Point> = {}): Point {
  return {
    key,
    label: null,
    at: null,
    values,
    n: values.map(() => 1),
    split: null,
    marks: null,
    marked: false,
    focus: false,
    next: null,
    conversation: null,
    color: null,
    axis: null,
    starts_at: null,
    ends_at: null,
    ...more,
  };
}

/** A quota week's point, the week that starts on Thursday `day` of November 2026 at 11:00 in Amsterdam. */
export const week = (day: number, values: (number | null)[], more: Partial<Point> = {}) => {
  const start = Date.UTC(2026, 10, day, 10);
  return point(new Date(start).toISOString(), values, { starts_at: new Date(start).toISOString(), ends_at: new Date(start + 7 * 86_400_000).toISOString(), ...more });
};

/** The point of a day of November 2026 in Amsterdam. */
export const day = (of: number, values: (number | null)[], more: Partial<Point> = {}) =>
  point(`2026-11-${String(of).padStart(2, '0')}`, values, {
    starts_at: new Date(Date.UTC(2026, 10, of - 1, 23)).toISOString(),
    ends_at: new Date(Date.UTC(2026, 10, of, 23)).toISOString(),
    ...more,
  });

/** A point in order, at `at`. */
export const ordered = (at: string, values: (number | null)[], more: Partial<Point> = {}) => point(at, values, { axis: at, ...more });

/** What a series stands along, a grain of time's or an order of a part's, by its label. */
const AXES = {
  qweek: 'Quota week',
  day: 'Day',
  weekday: 'Weekday',
  hod: 'Hour of day',
  session_start: 'Pilot session, in the order created',
  turn_seq: 'Pilot turn, in the order sent',
};

export function series(by: keyof typeof AXES, measures: Panel[], points: Point[], more: Partial<Series> = {}): Series {
  const order = by === 'session_start' || by === 'turn_seq';
  return {
    address: '#dash/t=all',
    look: [],
    notes: [],
    zone: 'Europe/Amsterdam',
    window: null,
    presentation: order ? 'order' : 'time',
    by: { key: by, label: AXES[by], group: order ? 'order' : 'time' },
    roll: { read: 10, before: 15 },
    measures,
    color: null,
    colored_by: null,
    all: { values: measures.map(() => 10), n: measures.map(() => 1), split: null, marks: null },
    points,
    total_points: points.length,
    off_axis: null,
    markers: [],
    ...more,
  };
}

/** A series of the measures of `state` under its address, on what the view stands along: `points`, their figures the ones `figures` has by the measures' keys, one a point; a sum and a count in columns, which a color splits, any other a point each, and All the sum of them. */
export function seriesAt(state: ViewState, points: readonly Point[], figures: Record<string, readonly (number | null)[]>, more: Partial<Series> = {}): Series {
  const keys = state.measures.map(measureKey);
  const measures = state.measures.map((measure, j) => {
    const label = measureWords(measure, WORDS);
    if (measure.kind !== 'simple') return ratio(keys[j], { label });
    const { aggregate } = measure;
    const sums = aggregate === 'sum' || aggregate === 'count';
    return panel(keys[j], { label, aggregate, format: aggregate === 'count' ? 'count' : 'usd', kind: sums ? 'column' : 'point', stacks: sums });
  });
  const of = (key: string, index: number) => figures[key]?.[index] ?? null;
  return series(
    asked(state, WORDS.dimensions) as keyof typeof AXES,
    measures,
    points.map((at, index) => ({ ...at, values: keys.map((key) => of(key, index)), n: keys.map(() => 1) })),
    {
      address: `#dash/${answerKey(state)}`,
      roll: state.roll,
      all: { values: keys.map((key) => points.reduce((sum, _, index) => sum + (of(key, index) ?? 0), 0)), n: keys.map(() => points.length), split: null, marks: null },
      ...more,
    },
  );
}

/** Where a version of the oven, `value`, was first seen, after the one before it. */
export const version = (at: string, value: string, before = '1.0'): Marker => ({ kind: 'oven_version', value, before, at });

/** Where `role` began to run on the model `value`, at high effort, after another. */
export const shift = (at: string, role: string, value: string, before = 'claude-opus-4-5'): Marker => ({ kind: 'model', role, value: { model: value, effort: 'high' }, before: { model: before, effort: null }, at });

/** The events of a series' points: of two kinds that are errors, `burnt` and `spilt`, and two that are none, `stirred` and `tasted`; `buckets` each point's by its key, its counts in that order. */
export const strip = (buckets: readonly (readonly [Point['key'], readonly [number, number, number, number]])[], more: Partial<Strip> = {}): Strip => ({
  address: '#dash/t=all',
  look: [],
  notes: [],
  zone: 'Europe/Amsterdam',
  window: null,
  by: { key: 'day', label: 'Day', group: 'time' },
  kinds: ['burnt', 'spilt', 'stirred', 'tasted'].map((key, at) => ({ key, label: `It ${key}`, is_error: at < 2, total: buckets.reduce((sum, [, counts]) => sum + counts[at], 0) })),
  buckets: buckets.map(([key, counts]) => ({ key, counts: [...counts], errors: counts[0] + counts[1] })),
  refused: null,
  ...more,
});

/** The catalogue's words for a series: those a view's parts have, with the grains it stands over, what Pilot's sessions and turns stand in order by, three kinds of marker, and its time, quota weeks 45 to 47 and before them one that has no number; the 47th is running. */
export const WORDS: Words = {
  dimensions: {
    ...DIMENSIONS,
    dimensions: [
      ...DIMENSIONS.dimensions!,
      dimension('qweek', 'time', { label: AXES.qweek, unit: 'quota_week', next: 'day' }),
      dimension('day', 'time', { label: AXES.day, unit: 'day', next: 'hod' }),
      dimension('weekday', 'time', { label: AXES.weekday }),
      dimension('hod', 'time', { label: AXES.hod }),
      dimension('session_start', 'order', { label: AXES.session_start, base: 'psession', next: 'pturn' }),
      dimension('turn_seq', 'order', { label: AXES.turn_seq, base: 'pturn', next: 'conversation' }),
    ],
    markers: [
      { key: 'oven_version', label: 'Oven version', line: 'Where a version of the oven was first seen', dimension: 'oven_version' },
      { key: 'pan_version', label: 'Pan version', line: 'Where a version of the pan was first seen', dimension: 'pan_version' },
      { key: 'model', label: 'Model and effort', line: 'Where the model or the effort a role ran with changed', dimension: null },
    ],
  },
  measures: MEASURES,
  time: { ...TIME, quota_weeks: [...TIME.quota_weeks!.slice(0, 3), { starts_at: '2026-10-29T10:00:00Z', ends_at: '2026-11-05T10:00:00Z', week: null, year: null, starts_on: '2026-10-29', running: false }] },
};

/** What `more` picks of a series is drawn, the rest as a state with no `dw=` has it. */
export const drawing = (answer: Series, more: Partial<Draw> = {}) => drawsOf(answer, { dots: null, cols: true, med: true, band: true, ...more });

/** An item's dot in the point at `at`. */
export const item = (at: number, value: number, more: Partial<Dot> = {}): Dot => ({ point: at, key: `i${value}`, label: null, value, at: '2026-11-12T10:00:00Z', focus: false, next: null, ...more });

/** The quartiles `[first, median, third]` as a band has them. */
export const quartiles = ([first, median, third]: readonly [number, number, number]) => ({ first, median, third });

/** A chart whose points stand 100 px apart, three of them at the least, the plot 74 px from its left and 18 px short of its right; half a week into the running one, on a text of 5 px a letter; every part of it drawn but those `draw` leaves out. */
export const layOut = (answer: Series, { width = 92 + 100 * answer.points.length, locale = 'nl-NL', now = '2026-11-22T22:00:00Z', draw = {} as Partial<Draw>, events = null as SeriesEvents | null, markers = null as ViewState['markers'], eventKinds = null as ViewState['events'], relative = false, focus = null as string | null } = {}) =>
  layOutSeries(answer, { width, measure: (text) => text.length * 5, words: WORDS, now: new Date(now), locale, events, draws: drawing(answer, draw), markers, eventKinds, relative, focus });

export const colored = (...others: number[]): Color => ({
  key: 'source',
  label: 'Source',
  values: others.map((folded, index) => ({ key: folded > 0 ? null : `s${index}`, label: folded > 0 ? `${folded} others` : `Source ${index}`, total: index + 1, others: folded })),
});
