/**
 * What the pointer reads off the rows (F164.3; the mockup's `rows.js`, `rowTip`, `labelTip` and
 * `drawCross`), from their geometry. Over a row's label its panel has the By and the row's whole
 * name; over the rest of the row every measure's figure, its multiple of the peers' median and its
 * n, the one of the column under the pointer marked, and the part of it a mark in the scope holds
 * with its share; and over a column whose figure the color splits, that split. The All row has its
 * figures and their n. The crosshair over a column's bars stands at the same place on every
 * column's scale, each line with the amount it stands for there, kept within its column. Pure, with
 * no DOM.
 */

import type { Measure } from './clip';
import { valueName } from './describe';
import { figure, multiple, percent, whole } from './figures';
import { valueFill } from './palette';
import { CROSS_SIZE, type CrossLine, type Spot, type TipLine } from './pointer';
import type { Layout, Rows, Scale } from './rows-layout';

type Row = Rows['rows'][number];

/** A cell's start before its column's bars. */
const BEFORE = 6;
/** The crosshair's words under the rows, over the medians'. */
const WORDS_UNDER = 13;

/** What is under the pointer: a row, by its place, or the All row; the column it is in, or the row's label. */
interface RowsHit {
  row: number | 'all';
  column: number | null;
  label: boolean;
}

/** What of the rows is at `spot`; none between the All row and the rows, and under them. */
export function rowsUnder({ all, top, rowHeight, rows, scales, head }: Layout, { x, y }: Spot): RowsHit | null {
  const at = Math.floor((y - top) / rowHeight);
  const row = y >= all.y && y < all.y + all.height ? 'all' : at >= 0 && at < rows.length ? at : null;
  if (row === null) return null;
  const column = scales.findIndex((scale) => x >= scale.x - BEFORE && x < scale.x - BEFORE + scale.width);
  return { row, column: column < 0 ? null : column, label: row !== 'all' && x < head.by.room };
}

/** The amount at the part `part` of a column's scale, in its figures' words. */
function amountAt({ most, by, format, whole: counts }: Scale, part: number): string {
  const amount = part * most;
  return by === null ? figure(format, counts ? Math.round(amount) : amount) : multiple(amount);
}

/** The crosshair at `spot`, a line a column; none off the columns' bars. */
export function rowsCross({ top, bottom, scales }: Layout, { x, y }: Spot, measure: Measure): CrossLine[] {
  const over = y < top || y >= bottom ? undefined : scales.find((scale) => x >= scale.x && x <= scale.x + scale.bar);
  if (over === undefined) return [];
  const part = (x - over.x) / over.bar;
  return scales.map((scale) => {
    const at = scale.x + part * scale.bar;
    const words = amountAt(scale, part);
    const half = measure(words, CROSS_SIZE, 400) / 2;
    return { x: at, top, bottom, on: scale === over, label: { x: Math.max(scale.x - 2 + half, Math.min(at, scale.x + scale.width - 12 - half)), y: bottom + WORDS_UNDER, words } };
  });
}

/** Each measure's figure on a line of the answer, its multiple of the median where `peers`, its n; and the part a mark holds, with its share. */
function figuresOf(rows: Rows, { values, n, marks }: Rows['all'], names: readonly string[], { on, peers }: { on: number | null; peers: boolean }): TipLine[] {
  return rows.measures.flatMap(({ format, median }, j): TipLine[] => {
    const value = values[j];
    const times = peers && value !== null && median ? ` · ${multiple(value / median)}` : '';
    const marked = marks?.[j];
    return [
      { kind: 'figure', name: names[j], words: `${figure(format, value)}${times} · n ${whole(n[j])}`, tone: j === on ? 'on' : undefined },
      ...(marked && value ? [{ kind: 'figure', name: '◇ marked', words: `${figure(format, marked)} · ${percent(marked / value)}`, tone: 'sub' } as const] : []),
    ];
  });
}

/** The color's split of the row's figure in the column `j`, its values in the color's order; none where it has one part or none. */
function splitOf({ measures, color, zone }: Rows, row: Row, j: number, { scales }: Layout, names: readonly string[]): TipLine[] {
  const parts = (row.split?.[j] ?? []).flatMap((amount, at) => (amount > 0 ? [{ amount, at }] : []));
  if (color === null || parts.length < 2) return [];
  const { by } = scales[j];
  const total = row.values[j];
  return [
    { kind: 'head', words: `${names[j]}, by ${color.label}`, inner: true },
    ...parts.map(({ amount, at }): TipLine => {
      const value = color.values[at];
      const said = by === null ? figure(measures[j].format, amount) : multiple(amount / by);
      return { kind: 'figure', name: valueName(color.key, value, zone), words: `${said}${total ? ` · ${percent(amount / total)}` : ''}`, fill: valueFill(value.others, at) };
    }),
  ];
}

/** The lines of the pointer's panel at `hit`; `names` the measures', `time` the view's in words. */
export function rowsTip(rows: Rows, layout: Layout, { row: at, column, label }: RowsHit, names: readonly string[], time: string): TipLine[] {
  if (at === 'all') return [{ kind: 'head', words: `All — ${time}` }, ...figuresOf(rows, rows.all, names, { on: column, peers: false })];
  const row = rows.rows[at];
  const drawn = layout.rows[at];
  const dated = drawn.at === null ? '' : ` — ${drawn.at}`;
  if (label) return [{ kind: 'head', words: `${rows.by.label} · ${drawn.whole}${dated}` }];
  return [
    { kind: 'head', words: `${drawn.whole}${dated}` },
    ...figuresOf(rows, row, names, { on: column, peers: true }),
    ...(column === null ? [] : splitOf(rows, row, column, layout, names)),
  ];
}
