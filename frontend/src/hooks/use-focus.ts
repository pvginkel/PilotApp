/**
 * The focus's moves (F164.7; the mockup's `main.js`, `openFocus` and `dropFocus`), each a new entry in the
 * tab at hand. A press on the ring at rest drops the focus, the drill and the chips staying. One on a
 * value's ring opens the view on it (`lib/dashboard/focus.ts`): the server's entry on the thing is asked,
 * then the rows of the view it leads to, which are read once for both this and the view: where its By
 * refuses every column the tab shows, the entry's own take their place. Until then the view stays as it
 * is; a move made meanwhile, another tab or another screen lets the opening go and cancels its reads, and
 * one that fails stands in the banner with its Retry (F160.8).
 */

import { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { shapeOf, useFailureShown } from '@/hooks/use-dashboard-view';
import { useScreenInView } from '@/hooks/use-screens';
import { openedOn, refusesAll, type Focus } from '@/lib/dashboard/focus';
import { answerQuery, entryQuery, knowLabel, stateOf } from '@/lib/dashboard/queries';
import { readState, withoutLook, type ViewState } from '@/lib/dashboard/state';

interface View {
  /** The tab's state as the address writes it, and as it is read; none before the server has. */
  now: string;
  state: ViewState | null;
  /** Moves the view to `next`, a new entry; and the state such a move comes to, its sort among it. */
  place: (next: ViewState) => void;
  landed: (next: ViewState) => ViewState;
}

export interface FocusMoves {
  /** The view opened on the value `key` of `part`, whose label the page was told. */
  open: (part: string, key: string, label: string | null) => void;
  drop: () => void;
  /** An opening is on its way. */
  opening: boolean;
}

export function useFocus({ now, state, place, landed }: View): FocusMoves {
  const queryClient = useQueryClient();
  const inView = useScreenInView();
  // The opening pressed last, from the state it was pressed at: a press on the same ring after a failure is another.
  const [asked, setAsked] = useState<{ focus: Focus; from: string; press: number } | null>(null);
  const opening = asked !== null && asked.from === now && inView ? asked : null;
  if (asked !== null && opening === null) setAsked(null);

  const entry = useQuery({ ...entryQuery(opening?.focus ?? null, opening?.press ?? 0), enabled: opening !== null });
  const given = opening === null || entry.data === undefined ? null : readState(stateOf(entry.data.address));
  const next = given === null ? null : openedOn(given, state!);
  const answer = useQuery({ ...answerQuery(next === null ? 'rows' : shapeOf(next), next === null ? '' : withoutLook(landed(next))), enabled: next !== null });
  useFailureShown(entry);
  useFailureShown(answer);

  const ready = next === null || answer.data === undefined ? null : refusesAll(answer.data) ? { ...next, measures: given!.measures } : next;
  useEffect(() => {
    if (ready !== null) place(ready);
  });

  return {
    open: (part, key, label) => {
      knowLabel(queryClient, part, key, label);
      setAsked((was) => ({ focus: { dimension: part, key }, from: now, press: (was?.press ?? 0) + 1 }));
    },
    drop: () => place({ ...state!, focus: null }),
    opening: opening !== null && !entry.isError && !answer.isError,
  };
}
