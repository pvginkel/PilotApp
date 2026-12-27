/**
 * The events under a series (F164.6; the mockup's `series.js`, `strip` and `readout`, and `events.js`):
 * the strip under the axis, which marks each point that holds an event of a kind drawn, an error's in
 * the danger colour, and what the pointer's panel counts of a point's, by their kind. They are an answer
 * of their own (`eventsQuery`), matched to the points by key, so that the series is drawn before it:
 * the strip's room is kept while it is on its way, and given up where it failed. An answer that holds no
 * event says why in the strip's place. The errors alone are drawn until a person chooses. Pure, with no
 * DOM; the kinds, their order and which are errors are the answer's.
 */

import type { components } from '@/lib/api/generated/types';
import { clip, type Measure } from './clip';
import { eventDrawn, type EventKind } from './events';
import { whole } from './figures';
import type { TipLine } from './pointer';
import type { Series } from './series-layout';
import type { ViewState } from './state';

export type Strip = components['schemas']['StripResponseSchema.7edbcdf'];
type Kind = Strip['kinds'][number];
type Point = Series['points'][number];
type Chosen = ViewState['events'];

/** The events of a series as they stand: their answer, on their way, or failed. */
export type SeriesEvents = Strip | 'waiting' | 'failed';

/** What stands in the strip's place where its events failed. */
export const EVENTS_FAILED = 'The events did not load: the chart is drawn without them';

/** The strip's room under the axis; from the axis to its track, and the track's height. */
const ROOM = 14;
const UNDER = 7;
const TRACK = 6;
/** The size of its words (dashboard.css, `.evlab`). */
const WORDS_SIZE = 10;
/** The step past which the cells of two points stand apart, and the least width of a cell, an error's more. */
const APART = 5;
const LEAST = 1;
const LEAST_ERROR = 2;

/** The strip drawn. */
export interface StripMarks {
  /** Its track. */
  top: number;
  height: number;
  /** The baseline of its words. */
  baseline: number;
  /** The cells of the points with a kind drawn, one path each: those with none that is an error, and those with one, over them. */
  others: string | null;
  errors: string | null;
  /** Why it holds none, in the track's place. */
  none: string | null;
}

const answered = (events: SeriesEvents | null): events is Strip => events !== null && typeof events !== 'string';

const drawnUnder = (chosen: Chosen, { key, is_error: isError }: Kind) => eventDrawn(chosen, key, isError);

/** Why `strip` holds no event; none where it holds one. */
const whyNone = ({ refused, kinds }: Strip): string | null => refused ?? (kinds.length === 0 ? 'No events in this scope' : null);

/** The room the strip of `events` takes under the axis. */
export const stripRoom = (events: SeriesEvents | null): number => (events === null || events === 'failed' ? 0 : ROOM);

/** Where the points stand: the plot's sides, one point to the next, and the axis. */
interface Axis {
  left: number;
  right: number;
  step: number;
  axis: number;
}

const path = (cells: readonly string[]) => (cells.length === 0 ? null : cells.join(''));

/** The strip of `events` under the points of `series`, of the kinds drawn by `chosen`; none before they have come. */
export function stripMarks(events: SeriesEvents | null, { points }: Series, chosen: Chosen, { left, right, step, axis }: Axis, measure: Measure): StripMarks | null {
  if (!answered(events)) return null;
  const top = axis + UNDER;
  const why = whyNone(events);
  const buckets = new Map(events.buckets.map((bucket) => [bucket.key, bucket.counts]));
  const kinds = events.kinds.map((kind) => ({ isError: kind.is_error, drawn: drawnUnder(chosen, kind) }));
  const others: string[] = [];
  const errors: string[] = [];
  const inset = step > APART ? 2 : 0;
  points.forEach(({ key }, index) => {
    const counts = buckets.get(key);
    const held = counts === undefined ? [] : kinds.filter(({ drawn }, at) => drawn && counts[at] > 0);
    if (held.length === 0) return;
    const isError = held.some((kind) => kind.isError);
    const width = Math.max(step - inset, isError ? LEAST_ERROR : LEAST);
    const x = left + (index + 0.5) * step - width / 2;
    (isError ? errors : others).push(`M${x.toFixed(2)},${top}h${width.toFixed(2)}v${TRACK}h-${width.toFixed(2)}z`);
  });
  return { top, height: TRACK, baseline: top + TRACK - 0.5, others: path(others), errors: path(errors), none: why === null ? null : clip(why, right - left, measure, WORDS_SIZE) };
}

/** The lines of the pointer's panel of the events of `point`, how many and each kind's, the errors first, one not drawn by `chosen` told apart; none where it holds none. */
export function eventLines(events: SeriesEvents | null, { key }: Point, chosen: Chosen): TipLine[] {
  if (!answered(events)) return [];
  const counts = events.buckets.find((bucket) => bucket.key === key)?.counts ?? [];
  const total = counts.reduce((sum, count) => sum + count, 0);
  if (total === 0) return [];
  return [
    { kind: 'head', words: `${whole(total)} ${total === 1 ? 'event' : 'events'}`, inner: true },
    ...events.kinds.flatMap((kind, at): TipLine[] =>
      counts[at] > 0 ? [{ kind: 'event', name: kind.label, words: whole(counts[at]), isError: kind.is_error, drawn: drawnUnder(chosen, kind) }] : [],
    ),
  ];
}

/** The kinds of the events of `strip`, the errors first, each counted in `view`, what of the series is in view. */
export function eventsOf({ kinds, buckets }: Strip, { points }: Series, chosen: Chosen): EventKind[] {
  const inView = new Set(points.map((point) => point.key));
  const held = buckets.filter((bucket) => inView.has(bucket.key));
  return kinds.map((kind, at) => ({
    key: kind.key,
    label: kind.label,
    isError: kind.is_error,
    count: held.reduce((sum, { counts }) => sum + counts[at], 0),
    drawn: drawnUnder(chosen, kind),
  }));
}
