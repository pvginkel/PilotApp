/**
 * A series' markers (F164.2, F164.3; the mockup's `series.js`): where a value of a kind's dimension, a
 * version, was first seen, and where the model or the effort a role ran with changed. Each stands at
 * its moment on the axis as a dashed line across the panels, its label over them on the first of two
 * lines where it meets no other, the running week's words among them, at the line's right or, where
 * that runs off the chart, at its left; one that fits on neither is left out and its line kept, and
 * the pointer's panel names it with the rest of its point's (`series-pointer.ts`). The kinds, and
 * their names, are the catalogue's; which of them are drawn is the state's `mk=`. Pure, with no DOM.
 */

import { clip, type Measure } from './clip';
import { dayTime } from './dates';
import type { Words } from './describe';
import type { Series } from './series-layout';
import { placing } from './series-place';
import type { ViewState } from './state';

type Marker = Series['markers'][number];
type Shift = Extract<Marker, { role: string }>;
type Configuration = Shift['value'];
type Shown = ViewState['markers'];

/** The size of a marker's label (dashboard.css, `.markerlab`), and the room it takes at the most. */
const LABEL_SIZE = 10.5;
const WIDEST = 260;
/** From a marker's line to its label, and from the label to the chart's edge; and the room kept past the label's end. */
const BESIDE = 3;
const GAP = 6;
/** The two lines of labels, by their baselines over the plot's top, the lower one first. */
const LINES = [6, 16];
/** From a label's baseline down to where its line begins. */
const DROP = 2;

/** A marker drawn. */
export interface MarkerMark {
  /** The point it is in, by its place. */
  point: number;
  x: number;
  /** Where its line begins: under its label, or at the plot's top where that is left out. */
  top: number;
  /** A change of a role's configuration; else a value first seen. */
  shift: boolean;
  /** What it marks, in full. */
  words: string;
  /** Its label, which begins at its place, or ends there (`end`). */
  label: { x: number; y: number; words: string; end: boolean } | null;
}

/** The kinds of the catalogue. */
export const markerKinds = ({ dimensions }: Pick<Words, 'dimensions'>) => dimensions?.markers ?? [];

const isShift = (marker: Marker): marker is Shift => 'role' in marker;

/** The markers of `series` that fall among its points, each with its place on the axis, the earliest first. */
export function placedMarkers(series: Series): { marker: Marker; place: number }[] {
  const place = placing(series);
  return series.markers
    .map((marker) => ({ marker, at: Date.parse(marker.at) }))
    .sort((one, other) => one.at - other.at)
    .flatMap(({ marker, at }) => {
      const found = place(at);
      return found === null ? [] : [{ marker, place: found }];
    });
}

const configured = ({ model, effort }: Configuration) => [model, effort].filter((part) => part !== null).join(' ');

/** A configuration in a label, whose room is short: its model without the name every one of them begins with. */
const inShort = ({ model, effort }: Configuration) => configured({ model: model.replace(/^claude-/, ''), effort });

/** What a marker says: its label, uncut, and what it marks, in full. */
function wordsOf(marker: Marker, zone: string, words: Pick<Words, 'dimensions'>): { label: string; full: string } {
  const at = dayTime(marker.at, zone);
  if (isShift(marker)) {
    const { role, before, value } = marker;
    return { label: `${role}: ${inShort(before)} → ${inShort(value)}`, full: `${role}: ${configured(before)} → ${configured(value)}, from ${at}` };
  }
  const kind = markerKinds(words).find((each) => each.key === marker.kind)?.label ?? marker.kind;
  const label = `${kind} ${marker.value}`;
  return { label, full: `${label}, first seen ${at} (the one before it: ${marker.before})` };
}

/** The plot the markers are drawn on, and what of its two lines of labels is taken: each a stretch from one x to the other. */
interface Plot {
  left: number;
  /** From one point to the next. */
  step: number;
  top: number;
  width: number;
  /** The stretch of the upper line the running week's words take; none without them. */
  running: readonly [number, number] | null;
}

/** The markers of `series` that `shown` names, each drawn on `plot`. */
export function drawnMarkers(series: Series, shown: Shown, { left, step, top, width, running }: Plot, words: Pick<Words, 'dimensions'>, measure: Measure): MarkerMark[] {
  const taken: (readonly [number, number])[][] = [[], running === null ? [] : [running]];
  const last = series.points.length - 1;
  return placedMarkers(series)
    .filter(({ marker }) => shown === null || shown.includes(marker.kind))
    .map(({ marker, place }) => {
      const x = left + place * step;
      const { label, full } = wordsOf(marker, series.zone, words);
      const cut = clip(label, WIDEST, measure, LABEL_SIZE);
      const wide = BESIDE + measure(cut, LABEL_SIZE, 400);
      const end = x + wide + BESIDE > width;
      const span = end ? ([x - wide - GAP, x] as const) : ([x, x + wide + GAP] as const);
      const line = span[0] < 0 ? -1 : taken.findIndex((spans) => spans.every(([from, to]) => span[1] <= from || span[0] >= to));
      if (line >= 0) taken[line].push(span);
      return {
        point: Math.min(last, Math.floor(place)),
        x,
        top: line < 0 ? top : top - LINES[line] + DROP,
        shift: isShift(marker),
        words: full,
        label: line < 0 ? null : { x: end ? x - BESIDE : x + BESIDE, y: top - LINES[line], words: cut, end },
      };
    });
}
