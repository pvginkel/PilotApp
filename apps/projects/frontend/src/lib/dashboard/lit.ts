/**
 * Which of a color's values are lit (F164.4; the mockup's `lit.js`), whatever the chart the legend
 * stands over. A value is lit or muted, and one muted is drawn faint where it stands, never left out.
 * A press on a value while every one is lit lights it alone; on a muted one it lights that as well; on a
 * lit one it mutes it, and on the last one lit it lights them all again. What is lit is the state's
 * `lit=`, a part of its look: one that lights none of the values the answer has lights them all, as one
 * that lights each of them does. Pure, with no DOM.
 */

import type { ViewState } from './state';

/** A color's value as a state's `lit=` holds it, none for the value of none. */
export type LitValue = NonNullable<ViewState['lit']>[number];

/** The values folded into one, which light as one. */
export const FOLDED = '…';

/** The values lit while others are muted; none where every one is lit. */
export type Lit = ReadonlySet<LitValue> | null;

const someOf = (lit: ReadonlySet<LitValue>, values: readonly LitValue[]): Lit => (lit.size > 0 && lit.size < values.length ? lit : null);

/** Which of `values`, the legend's, a view whose state lights `lit` shows lit. */
export const litOf = (lit: ViewState['lit'], values: readonly LitValue[]): Lit => someOf(new Set(lit?.filter((value) => values.includes(value))), values);

/** What a press on `value` lights of `values`, `lit` being lit. */
export function pressed(lit: Lit, value: LitValue, values: readonly LitValue[]): Lit {
  const next = new Set(lit);
  if (!next.delete(value)) next.add(value);
  return someOf(next, values);
}

/** What the chart shows lit with the pointer over the label of `value`: what lighting it would, and over one lit already what is lit. */
export const shownOver = (lit: Lit, value: LitValue, values: readonly LitValue[]): Lit => (lit?.has(value) ? lit : pressed(lit, value, values));

/** What a press on the label of `value` does, for its tooltip. */
export function litDoes(lit: Lit, value: LitValue): string {
  if (lit === null) return 'Light this one alone, the rest muted';
  if (!lit.has(value)) return 'Light this one as well';
  return lit.size === 1 ? 'Light them all again' : 'Mute this one';
}
