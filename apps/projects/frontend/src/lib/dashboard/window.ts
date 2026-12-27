/**
 * A chart's window (F164.5; the mockup's `zoom.js`): the stretch of its axis it draws, which the
 * view's state holds as `z=`, in epoch seconds, none for the whole. A gesture and the tools of the
 * card's bar move it on the chart's own line, a series' in points (`series-window.ts`), so that it
 * can stand between two of them as it moves: the line says where a window of the state's lies on it
 * and which one a stretch of it comes to.
 *
 * A window lies in one place, the view's time, By, presentation with its grain, drill, chips, quick
 * filters and focus: a move of the page's that changes one of them lets it go (`windowed`). Undo goes
 * back over a tab's zooms, a pan being none, to the exact window before each (`Steps`), for as long
 * as the window is the one they led to. Pure, with no DOM.
 */

import type { TipLine } from './pointer';
import { placeKey, type ViewState } from './state';

/** A window as the state holds it, none for the whole axis. */
export type Zoom = ViewState['zoom'];

/** A stretch of a chart's line, from its start to its end, exclusive. */
export type Span = readonly [from: number, to: number];

/** The line a chart's windows lie on, and what they hold in words. */
export interface WindowLine {
  /** All of it, and what its window is, for Fit. */
  whole: Span;
  wholeWords: string;
  /** The least a window holds. */
  least: number;
  /** Where the window `zoom` lies on it, as the chart draws it. */
  spanOf: (zoom: Zoom) => Span;
  /** The window the stretch `span` comes to. */
  zoomOf: (span: Span) => Zoom;
  /** What a drag from one place of it to another takes in. */
  covering: (span: Span) => Span;
  /** What the window `zoom` holds. */
  words: (zoom: Zoom) => string;
  /** The panel of a drag that zooms from the window `from` into `into`. */
  brushed: (into: Zoom, from: Zoom) => TipLine[];
}

export const sameZoom = (one: Zoom, other: Zoom) => one?.[0] === other?.[0] && one?.[1] === other?.[1];

/** `span` on its line: no shorter than the least, about its middle, and moved inside the whole. */
export function onLine({ whole: [low, high], least }: Pick<WindowLine, 'whole' | 'least'>, [from, to]: Span): Span {
  const wide = Math.max(to - from, least);
  const width = Math.min(wide, high - low);
  const start = Math.max(low, Math.min((from + to - wide) / 2, high - width));
  return [start, start + width];
}

export const panned = ([from, to]: Span, by: number): Span => [from + by, to + by];

/** `span` `by` times as wide, the place `about` standing still in it, its middle by default. */
export const scaled = ([from, to]: Span, by: number, about = (from + to) / 2): Span => [about - (about - from) * by, about + (to - about) * by];

/** How many times as wide a turn of the wheel by `delta` makes a window: a notch about one and a half, a pinch's small steps less. */
export const wheelScale = (delta: number) => Math.exp(Math.max(-1, Math.min(1, delta * 0.004)));

/** The view moved from `was` to `next`, its window let go where it lay in another place. */
export const windowed = (was: ViewState, next: ViewState): ViewState => (next.zoom === null || placeKey(was) === placeKey(next) ? next : { ...next, zoom: null });

/** The windows a tab had before each of its zooms, the latest last, with the window they led to and the place it lies in. */
export interface Steps {
  place: string;
  zoom: Zoom;
  before: readonly Zoom[];
}

/** The windows Undo goes back to from `state`; none where they led to another. */
export const stepsAt = (steps: Steps | undefined, state: ViewState): readonly Zoom[] =>
  steps !== undefined && steps.place === placeKey(state) && sameZoom(steps.zoom, state.zoom) ? steps.before : [];

/** The steps once the window of `state` has moved to `zoom`, a step more where it `zoomed`. */
export function stepped(steps: Steps | undefined, state: ViewState, zoom: Zoom, zoomed: boolean): Steps {
  const before = stepsAt(steps, state);
  return { place: placeKey(state), zoom, before: zoomed ? [...before, state.zoom] : before };
}

/** The steps once Undo has gone back over the last of `before`, of which there is one: its window is the view's again. */
export const undone = (before: readonly Zoom[], state: ViewState): Steps => ({ place: placeKey(state), zoom: before.at(-1)!, before: before.slice(0, -1) });
