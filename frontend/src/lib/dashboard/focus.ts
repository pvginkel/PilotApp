/**
 * The focus (F164.7; the mockup's `rows.js`, `focusOf`, and `main.js`, `openFocus`): the thing a view is
 * opened on, `f=`, which no chip names. Its ring is its control: at rest on what holds it, where a press
 * drops it, and under the pointer on a value a view can be opened on. Which parts have such values is the
 * catalogue's (F154.4), and which rows, points and items hold the focus the answer's, which marks none
 * where every one does.
 *
 * A view opened on a thing is the server's entry on it, its time, its drill and its By, showing what the
 * tab showed: its columns, its color, Relative and what its chart draws, but neither the values lit nor
 * the way it was presented. Pure, with no DOM.
 */

import type { Answer, Catalogue } from './queries';
import type { ViewState } from './state';

export type Focus = NonNullable<ViewState['focus']>;

type Dimension = NonNullable<Catalogue['dimensions']>[number];

/** The ring, as text draws it. */
export const RING = '◎';

/** What a press on the ring at rest does, for its tooltip. */
export const DROPS = 'The focus. A click drops it; the drill path and the filters stay';

/** What a press on the ring of a value of `part` does, for its tooltip. */
export const opensOn = (part: Dimension) => `Focus on this ${part.one ?? part.label}: open the view on it`;

/** Where a value's ring shows: always, its row holding the focus, or under the pointer, a view opening on it. */
export type Ring = 'rest' | 'hover';

/** The ring of the value `key` of `part` in a view opened on `focus`, `holds` whether its row holds it; none for a value no view opens on, and for the focus itself in a view where everything holds it. */
export function ringOf(part: Dimension | undefined, { key, holds }: { key: string | null; holds: boolean }, focus: Focus | null): Ring | null {
  if (holds) return 'rest';
  if (part === undefined || !part.focus || key === null) return null;
  return focus !== null && focus.dimension === part.key && focus.key === key ? null : 'hover';
}

/** The view opened on a thing, `entry` the server's entry on it and `state` the view the tab was at. */
export const openedOn = (entry: ViewState, { measures, color, relative, markers, draw, roll, events }: ViewState): ViewState => ({
  ...entry,
  measures,
  color,
  relative,
  markers,
  draw,
  roll,
  events,
});

/** Whether the By of `answer` refuses every one of its measures, with none standing in: the view has no figure to show. */
export const refusesAll = ({ measures }: Answer): boolean => measures.every(({ refused, stand_in: standIn }) => refused !== null && standIn === null);
