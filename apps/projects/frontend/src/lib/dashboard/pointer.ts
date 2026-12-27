/**
 * What follows the pointer over a chart (F164.3; the mockup's `util.js`, `tip`): the lines of its
 * panel, which each chart words for itself (`rows-pointer.ts`, `series-pointer.ts`), where the panel
 * stands, and the crosshair's lines. Pure, with no DOM: `use-chart-pointer.ts` follows the pointer
 * and `pointer-paint.ts` draws both.
 */

/** A place on a chart in the chart's own coordinates, or on the page, in the page's pixels. */
export interface Spot {
  x: number;
  y: number;
}

/** A line of the pointer's panel. */
export type TipLine =
  /** What is under the pointer; or, `inner`, what the lines after it are of. */
  | { kind: 'head'; words: string; inner?: boolean }
  /** A figure at its name: the one the pointer is on (`on`), one of the line above it (`sub`), a color's value with its hue. */
  | { kind: 'figure'; name: string; words: string; tone?: 'on' | 'sub'; fill?: string }
  /** A marker, in its line's colour: a change of a role's configuration, or a value first seen. */
  | { kind: 'marker'; words: string; shift: boolean }
  /** A kind of event and how many: an error's told apart, and one whose kind the chart does not draw. */
  | { kind: 'event'; name: string; words: string; isError: boolean; drawn: boolean }
  | { kind: 'note'; words: string };

/** A vertical line of a chart's crosshair: the one the pointer is on, or one that stands at the same place elsewhere; with its words where it carries some. */
export interface CrossLine {
  x: number;
  top: number;
  bottom: number;
  on: boolean;
  label: { x: number; y: number; words: string } | null;
}

/** The size of the crosshair's words (dashboard.css, `.crosslab`). */
export const CROSS_SIZE = 11;

/** From the pointer to the panel, and from the panel to the window's edge. */
const GAP = 14;
const EDGE = 8;

interface Size {
  width: number;
  height: number;
}

/**
 * Where the panel stands, by the pointer: at its right and under it; at its left where the right has
 * no room; no lower than the window's foot. Where neither side has room it stands at the window's
 * left edge, over the pointer where there is none under it, so that it never covers what the
 * pointer is on.
 */
export function tipSpot(pointer: Spot, size: Size, window: Size): Spot {
  const right = pointer.x + GAP;
  const left = pointer.x - GAP - size.width;
  const under = pointer.y + GAP;
  const lowest = window.height - EDGE - size.height;
  const beside = right + size.width <= window.width - EDGE ? right : left >= EDGE ? left : null;
  const y = under > lowest && beside === null ? pointer.y - GAP - size.height : Math.min(under, lowest);
  return { x: beside ?? EDGE, y: Math.max(EDGE, y) };
}
