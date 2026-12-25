/**
 * The drawer of a view (F165.1; `items-drawer.tsx`): what opens it and what is done in it, each in place
 * of the entry. The Items toggle opens it on what it listed last, and closes it; a row's sign, a table's
 * row and the All row open it on their items. It asks nothing but its list (F160.6): the name of the row
 * and of the item it lists the calls of, which its head says, is known from what was pressed.
 */

import { useQueryClient } from '@tanstack/react-query';
import { itemKey, itemLeft, itemOpened, itemsOf, nameOf, type Item } from '@/lib/dashboard/items';
import { knowLabel, valueText } from '@/lib/dashboard/queries';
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
  /** From an item's calls back to the list. */
  back: () => void;
}

/** The moves of the drawer of the view at `state`, moved in place by `place`. */
export function useDrawer(state: ViewState | null, place: (next: ViewState) => void): DrawerMoves | null {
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
    back: () => place(itemLeft(state)),
  };
}
