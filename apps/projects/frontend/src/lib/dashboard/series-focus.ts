/**
 * The focus in a series (F164.7; the mockup's `series.js`, `focusRuns`): a ring round each point, or
 * item's dot, that holds it, and its label, which is its control, with the multiple of the panel's median
 * those come to. Points near each other share a label, so that none runs into another: it stands over the
 * highest of them, right of the first, or left of the last where that lies in the plot's last quarter or
 * the left has the room the right lacks, and says the lowest multiple and the highest where they differ,
 * "◎ #2 Sort the spices, 1.2×–3.4×". A name too long for its room is cut, its multiples kept. Pure, with no
 * DOM.
 */

import { clip, type Measure } from './clip';
import { multiple } from './figures';
import { RING } from './focus';

/** The ring's size. */
export const FOCUS_RADIUS = 9;

/** The label's text (dashboard.css, `.focuslab`), and the widest it is. */
const SIZE = 11.5;
const WEIGHT = 700;
const WIDEST = 260;
/** From a point to the label beside it, and from the highest point up to the label's foot; the least that is under the panel's top. */
const BESIDE = 12;
const OVER = 10;
/** The label's height over and under its foot, and the least between two labels. */
const ASCENT = 12;
const DESCENT = 3;
const APART = { x: 4, y: 2 };
/** The part of the plot past which a label stands at its points' left. */
const LATE = 0.75;

export interface FocusLabel {
  x: number;
  /** Its baseline. */
  y: number;
  /** It ends at `x`, where it else starts. */
  end: boolean;
  words: string;
}

/** A point that holds the focus, and its figure. */
export interface FocusMark {
  x: number;
  y: number;
  value: number;
}

/** The points one label is of: from the first to the last, the highest's place, and their least and largest figure. */
interface Run {
  from: number;
  to: number;
  y: number;
  low: number;
  high: number;
}

interface Placed {
  run: Run;
  label: FocusLabel;
  box: { left: number; right: number; top: number; bottom: number };
}

/** The panel's plot: its sides and its top. */
interface Room {
  left: number;
  right: number;
  top: number;
}

const joined = (one: Run, other: Run): Run => ({
  from: Math.min(one.from, other.from),
  to: Math.max(one.to, other.to),
  y: Math.min(one.y, other.y),
  low: Math.min(one.low, other.low),
  high: Math.max(one.high, other.high),
});

/** The multiples of `median` a run comes to, after its name; none where the panel has none. */
function timesOf({ low, high }: Run, median: number | null): string {
  if (!median) return '';
  const [least, most] = [multiple(low / median), multiple(high / median)];
  return `, ${least === most ? least : `${least}–${most}`}`;
}

const meet = ({ box: one }: Placed, { box: other }: Placed) =>
  one.left < other.right + APART.x && other.left < one.right + APART.x && one.top < other.bottom + APART.y && other.top < one.bottom + APART.y;

/** The labels of the focus `name` at `marks`, in a panel with the median `median`. */
export function focusLabels(marks: readonly FocusMark[], { name, median }: { name: string; median: number | null }, { left, right, top }: Room, measure: Measure): FocusLabel[] {
  const width = (words: string) => measure(words, SIZE, WEIGHT);
  const place = (run: Run): Placed => {
    const times = timesOf(run, median);
    const before = run.to - BESIDE - left;
    const after = right - run.from - BESIDE;
    const end = run.to > left + (right - left) * LATE || (after < before && after < Math.min(WIDEST, width(`${RING} ${name}${times}`)));
    const x = end ? run.to - BESIDE : run.from + BESIDE;
    const y = Math.max(run.y - OVER, top + OVER);
    const words = `${RING} ${clip(name, Math.min(WIDEST, end ? before : after) - width(`${RING} ${times}`), measure, SIZE, WEIGHT)}${times}`;
    const wide = width(words);
    return { run, label: { x, y, end, words }, box: { left: end ? x - wide : x, right: end ? x : x + wide, top: y - ASCENT, bottom: y + DESCENT } };
  };
  // Each point's label in turn, joined with every one it runs into, and with those the joined one then does.
  const runs: Placed[] = [];
  for (const { x, y, value } of marks) {
    let placed = place({ from: x, to: x, y, low: value, high: value });
    for (let at = runs.findIndex((run) => meet(run, placed)); at >= 0; at = runs.findIndex((run) => meet(run, placed))) {
      const [met] = runs.splice(at, 1);
      placed = place(joined(met.run, placed.run));
    }
    runs.push(placed);
  }
  return runs.map(({ label }) => label);
}
