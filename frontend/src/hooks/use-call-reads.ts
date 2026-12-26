/**
 * A Call of the chart opened in the reader (F165.2; the mockup's `main.js`, `openCall`), in place of the
 * entry: a row by Call says its conversation, and opens at once. A series' dot does not: the list of that
 * one call is asked, which says it, the view staying as it is until then. A move made meanwhile or another
 * screen lets the opening go and cancels its read, and one that fails stands in the banner with its Retry
 * (F160.8). A call the record no longer holds opens the items of the point it stood in.
 */

import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import type { SelectedFrom } from '@/hooks/use-call-selection';
import { useFailureShown } from '@/hooks/use-dashboard-view';
import { useScreenInView } from '@/hooks/use-screens';
import { itemsOf } from '@/lib/dashboard/items';
import { itemsQuery } from '@/lib/dashboard/queries';
import { readingFrom } from '@/lib/dashboard/reader';
import { itemsKey, readState, writeState, type ViewState } from '@/lib/dashboard/state';

export interface CallReads {
  /** The reader on the Call `call` of `conversation`, asked where it is none, from the row or the point `selected`. */
  read: (selected: string, call: number, conversation: string | null) => void;
  /** An opening is on its way. */
  opening: boolean;
}

/** The view whose rows are the Calls, listing calls. */
const BY_CALL = readState('t=all&by=call&m=cost.sum&col=none&ig=call');

/** The Calls of the view at `state`, moved in place by `place`, which takes that the call a move selects was pressed in the chart. */
export function useCallReads(state: ViewState | null, place: (next: ViewState, from: SelectedFrom) => void): CallReads {
  const inView = useScreenInView();
  const at = state === null ? null : writeState(state);
  // The opening pressed last, from the state it was pressed at.
  const [asked, setAsked] = useState<{ selected: string; call: number; from: string | null } | null>(null);
  const opening = asked !== null && asked.from === at && inView ? asked : null;

  const found = useQuery({ ...itemsQuery(opening === null ? '' : itemsKey(itemsOf(BY_CALL, { value: String(opening.call) }))), enabled: opening !== null });
  useFailureShown(found);
  const conversation = found.data?.items[0]?.conversation ?? null;
  const next =
    opening === null || found.data === undefined
      ? null
      : conversation === null
        ? itemsOf(state!, { value: opening.selected })
        : readingFrom(state!, opening.selected, conversation, opening.call);
  const there = next !== null && writeState(next) === at;
  if (asked !== null && (opening === null || there)) setAsked(null);
  useEffect(() => {
    if (next !== null && !there) place(next, 'chart');
  });

  return {
    read: (selected, call, known) => {
      if (known === null) setAsked({ selected, call, from: at });
      else place(readingFrom(state!, selected, known, call), 'chart');
    },
    opening: opening !== null && !found.isError,
  };
}
