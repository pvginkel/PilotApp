/**
 * The drawer of a view (F165.1; `items-drawer.tsx`): what opens it and what is done in it, each in place
 * of the entry. The Items toggle opens it on what it listed or read last, and closes it; a row's sign, a
 * table's row and the All row open it on their items. A conversation opens in its reader, at a call or at
 * none, from an item and from whatever names it, and another call is selected there (F165.2, F165.6), each
 * call with where it was pressed (`use-call-selection.ts`). It asks nothing but its list or the
 * conversation (F160.6): the name of the row, of the item it lists the calls of and of the conversation,
 * which its head says, is known from what was pressed.
 */

import { useQueryClient } from '@tanstack/react-query';
import type { SelectedFrom } from '@/hooks/use-call-selection';
import { itemKey, itemLeft, itemOpened, itemsOf, nameOf, type Item } from '@/lib/dashboard/items';
import { knowLabel, valueText } from '@/lib/dashboard/queries';
import { reading } from '@/lib/dashboard/reader';
import type { Rows } from '@/lib/dashboard/rows-layout';
import type { ViewState } from '@/lib/dashboard/state';

export interface DrawerMoves {
  toggle: () => void;
  close: () => void;
  /** The items of a row of the By, or of all of the view with none. */
  list: (row: Rows['rows'][number] | null) => void;
  /** The items at the grain `grain`. */
  grain: (grain: string) => void;
  /** The calls of `item`, one of the grain `grain`. */
  open: (grain: string, item: Item) => void;
  /** The conversation `conversation` read at its call `call`, or at none; `name` its name, none where the page was not told it. */
  read: (conversation: string, call: number | null, name: string | null) => void;
  /** A call of the conversation read, pressed on the rail or on its bar. */
  select: (call: number, from: 'rail' | 'bar') => void;
  /** From an item's calls, or a conversation, back to the list. */
  back: () => void;
}

/** The moves of the drawer of the view at `state`, moved in place by `place`, which takes where the call a move selects was pressed. */
export function useDrawer(state: ViewState | null, place: (next: ViewState, from?: SelectedFrom) => void): DrawerMoves | null {
  const queryClient = useQueryClient();
  if (state === null) return null;
  const close = () => place({ ...state, drawer: false });
  return {
    toggle: () => (state.drawer ? close() : place({ ...state, drawer: true })),
    close,
    list: (row) => {
      const value = row === null ? null : valueText(row.key);
      if (value !== null) knowLabel(queryClient, state.by, value, row!.label);
      place(itemsOf(state, row === null ? null : { value }));
    },
    grain: (grain) => place({ ...state, itemGrain: grain }),
    open: (grain, item) => {
      const key = itemKey(item);
      if (key !== null) knowLabel(queryClient, grain, key, nameOf(item));
      place(itemOpened(state, grain, key));
    },
    read: (conversation, call, name) => {
      if (name !== null) knowLabel(queryClient, 'conversation', conversation, name);
      place(reading(state, conversation, call), 'drawer');
    },
    select: (call, from) => place({ ...state, call }, from),
    back: () => place(itemLeft(state)),
  };
}
