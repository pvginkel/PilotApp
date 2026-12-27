/**
 * The call selected in the conversation the drawer reads (F165.6; the mockup's `main.js`, `select`), the
 * state's `call=`: one for every place that marks it, the reader's rail, the call's bar and the chart
 * drawn. Each takes it as the same object, a new one at every press, one on the call selected already
 * among them, and scrolls to it where the press was in another place than its own: the reader by
 * `use-reader-scroll.ts`, a chart by `useCallShown`, the rows in `use-selected-row.ts`. A call the address names, by a link, a tab come back
 * to or a step back in the history, was selected in none.
 */

import { useLayoutEffect, useRef, useState } from 'react';
import { selectedIn } from '@/lib/dashboard/reader';
import type { ViewState } from '@/lib/dashboard/state';

/** Where a call is selected: in the chart, on the reader's rail, by its bar, or anywhere else in the drawer. */
export type SelectedFrom = 'chart' | 'rail' | 'bar' | 'drawer';

export interface CallSelection {
  call: number;
  /** None for a call the address names. */
  from: SelectedFrom | null;
}

/** The selection of the view at `state`, none where its drawer reads no conversation or none of its calls is selected; and what says where a call was selected, with the move that selects it. */
export function useCallSelection(state: ViewState | null): [CallSelection | null, (selection: CallSelection) => void] {
  const [selection, setSelection] = useState<CallSelection | null>(null);
  const call = state === null ? null : selectedIn(state);
  // A press is told before the state it moves to has come: only a call the state changes to unpressed is the address's.
  const [held, setHeld] = useState<number | null>(null);
  if (call !== held) {
    setHeld(call);
    if ((selection?.call ?? null) !== call) setSelection(call === null ? null : { call, from: null });
  }
  return [selection, setSelection];
}

/** Has a chart bring the call selected into sight, by `show`, once it marks it: one pressed elsewhere, and not one the address names, which leaves the view where it opens. */
export function useCallShown(selection: CallSelection | null, show: () => void): void {
  const seen = useRef(selection);
  useLayoutEffect(() => {
    if (seen.current === selection) return;
    seen.current = selection;
    if (selection !== null && selection.from !== null && selection.from !== 'chart') show();
  });
}
