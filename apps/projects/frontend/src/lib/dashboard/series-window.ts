/**
 * A series' window (F164.5; the mockup's `series.js`, `windowIdx`, `zOf`, `viewOf` and `tools`): a
 * slice of the points that were loaded, its bands, its outliers, its items' dots and its markers with
 * them, so that nothing is asked again and each panel's scale fits what is in view. The window is the
 * state's, in epoch seconds, and holds the points whose place it takes in, a week's or a day's its
 * middle, one in order its time; one that holds none, or a series whose axis is no line, a weekday's or
 * an hour's whose values come round again, draws them all. On its line a point is one long, and a
 * window holds whole points, two at the least. Pure, with no DOM.
 */

import { dayTime } from './dates';
import { weekWords, type Words } from './describe';
import { whole } from './figures';
import type { Series } from './series-layout';
import { placing } from './series-place';
import { orderedNoun } from './series-words';
import { dayWords, readBound, WEEKDAYS, weekdayOf } from './time';
import type { Span, WindowLine, Zoom } from './window';

type Point = Series['points'][number];
type Panel = Series['measures'][number];
type Naming = Pick<Words, 'dimensions' | 'time'>;

/** The points a window holds at the least. */
const LEAST = 2;

const seconds = (at: string) => Date.parse(at) / 1000;

/** The axis is a line: the points stand in order, or each is a span of time. */
const isLine = ({ presentation, points }: Series) => presentation === 'order' || points.some((point) => point.starts_at !== null);

/** A point's place on the line, in epoch seconds. */
const placed = ({ presentation }: Series, { axis, starts_at: starts, ends_at: ends }: Point) => (presentation === 'order' ? seconds(axis!) : (seconds(starts!) + seconds(ends!)) / 2);

/** The first and the last point the window `zoom` holds; all of them with none, or where it holds none. */
function pointsIn(series: Series, zoom: Zoom): [first: number, last: number] {
  const { points } = series;
  const all: [number, number] = [0, points.length - 1];
  if (zoom === null || !isLine(series)) return all;
  const held = points.flatMap((point, index) => {
    const at = placed(series, point);
    return at >= zoom[0] && at <= zoom[1] ? [index] : [];
  });
  return held.length === 0 ? all : [held[0], held.at(-1)!];
}

/**
 * The window that holds the points from `first` to `last`, none for all of them: over time from where
 * the first starts to where the last ends, in order halfway to the points beside them; in whole
 * seconds where those hold the same points, else finer than the points' own times, a millisecond.
 * Points of one moment that stand between others of it are not told apart from them: the window holds
 * every point of the moment.
 */
function windowOf(series: Series, first: number, last: number): Zoom {
  const { points, presentation } = series;
  if (first === 0 && last === points.length - 1) return null;
  const at = (index: number) => placed(series, points[index]);
  const [from, to] =
    presentation === 'order'
      ? [first === 0 ? at(first) : (at(first - 1) + at(first)) / 2, last === points.length - 1 ? at(last) : (at(last) + at(last + 1)) / 2]
      : [seconds(points[first].starts_at!), seconds(points[last].ends_at!)];
  if (from === to) return windowOf(series, ...pointsIn(series, [from, to]));
  const round: Zoom = [Math.floor(from), Math.ceil(to)];
  const held = pointsIn(series, round);
  return held[0] === first && held[1] === last ? round : [Math.round(from * 10_000) / 10_000, Math.round(to * 10_000) / 10_000];
}

/** What the panel `j` has of the points from `first` to `last`, each by its place among them. */
function panelIn(series: Series, j: number, first: number, last: number): Panel {
  const { roll, points } = series;
  const panel = series.measures[j];
  const { band, dots, before, kind } = panel;
  // The marks its band and its outliers are of, by their places: its items, or its points.
  const marks = kind === 'items' ? (dots ?? []).map(({ point }) => point) : points.map((_, index) => index);
  const kept = marks.flatMap((point, at) => (point >= first && point <= last ? [at] : []));
  const places = new Map(kept.map((at, index) => [at, index]));
  // What the band has read ahead of the first in view: what it read before the first point, and what is out of view before it.
  const ahead = marks.filter((point) => point < first && (kind === 'items' || points[point].values[j] !== null)).length;
  return {
    ...panel,
    outliers: panel.outliers.flatMap((at) => places.get(at) ?? []),
    band: band === null ? null : kept.map((at) => band[at]),
    before: band === null ? before : Math.min(before + ahead, Math.max(roll.read, roll.before)),
    dots: dots === null ? null : dots.flatMap((dot) => (dot.point >= first && dot.point <= last ? [{ ...dot, point: dot.point - first }] : [])),
  };
}

/** The markers of `series` that fall among the points of `view`, those of it from `first` on. */
function markersIn(series: Series, view: Series, first: number): Series['markers'] {
  const place = placing(view);
  // In order a moment stands at the first point no earlier: one no later than the point before the view's first stands there, out of view.
  const after = series.presentation === 'order' && first > 0 ? Date.parse(series.points[first - 1].axis!) : -Infinity;
  return series.markers.filter((marker) => {
    const at = Date.parse(marker.at);
    return at > after && place(at) !== null;
  });
}

/** `series` as the window `zoom` has it: the points it holds, each panel with what is of them, and the markers among them; how many points there are in all stays. */
export function inWindow(series: Series, zoom: Zoom): Series {
  const [first, last] = pointsIn(series, zoom);
  if (last - first === series.points.length - 1) return series;
  const view = { ...series, points: series.points.slice(first, last + 1), measures: series.measures.map((_, j) => panelIn(series, j, first, last)) };
  return { ...view, markers: markersIn(series, view, first) };
}

/** A point by its place on the line: its week, its day, or in order its time. */
function pointWords({ by, zone, presentation }: Series, { key, axis, starts_at: starts }: Point, words: Naming): string {
  if (presentation === 'order') return dayTime(axis!, zone);
  if (by.key === 'qweek') return `Week ${weekWords(starts!, words)}`;
  return `${WEEKDAYS[weekdayOf(readBound(String(key)))]} ${dayWords(starts!, zone)}`;
}

/** What `count` points are. */
function nounOf(series: Series, count: number, words: Naming): string {
  const noun = series.presentation === 'order' ? orderedNoun(series, words) : series.by.key === 'qweek' ? { one: 'week', many: 'weeks' } : { one: 'day', many: 'days' };
  return (count === 1 ? noun?.one : noun?.many) ?? (count === 1 ? 'point' : 'points');
}

/** The line a series' windows lie on, from the first point's start, 0, to the last one's end; none where its axis is no line, or it has no point. */
export function seriesLine(series: Series, words: Naming): WindowLine | null {
  const { points } = series;
  const count = points.length;
  if (count === 0 || !isLine(series)) return null;
  const least = Math.min(LEAST, count);
  const ends = ([first, last]: readonly [number, number]) => [...new Set([first, last].map((at) => pointWords(series, points[at], words)))].join(' → ');
  const spanOf = (zoom: Zoom): Span => {
    const [first, last] = pointsIn(series, zoom);
    return [first, last + 1];
  };
  return {
    whole: [0, count],
    wholeWords: 'The whole axis',
    least,
    spanOf,
    zoomOf: ([from, to]) => {
      const held = Math.max(least, Math.min(count, Math.round(to - from)));
      const first = Math.max(0, Math.min(Math.round(from), count - held));
      return windowOf(series, first, first + held - 1);
    },
    covering: ([from, to]) => [Math.floor(from), Math.ceil(to)],
    words: (zoom) => {
      const held = pointsIn(series, zoom);
      const n = held[1] - held[0] + 1;
      return `${ends(held)} · ${n < count ? `${whole(n)} of ` : ''}${whole(count)} ${nounOf(series, count, words)}${n < count ? ' (zoomed)' : ''}`;
    },
    brushed: (into, from) => {
      const held = pointsIn(series, into);
      const [start, end] = spanOf(from);
      return [
        { kind: 'head', words: `Zoom into ${ends(held)}` },
        { kind: 'note', words: `${whole(held[1] - held[0] + 1)} of the ${whole(end - start)} ${nounOf(series, end - start, words)} in view` },
      ];
    },
  };
}
