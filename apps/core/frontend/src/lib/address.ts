/**
 * The address bar and the browser's history, which are the page's alone: no app's frame has a part in either. An
 * address in it is an app's or one of the page's own, and is kept as it was written, since what is in an app's
 * means something to that app alone.
 */

import { useSyncExternalStore } from 'react';
import { createBrowserHistory, type RouterHistory } from '@tanstack/react-router';
import type { Arrival, Place } from 'pilot-core-frame';

/**
 * The browser's history for a router that leaves the address as it finds it. By itself the router writes the one it
 * starts at anew, in a form of its own, with other characters escaped than were. It does so by the one replace of
 * its own that passes by what could hold a move back, and waits to hear of it.
 */
export function keptAsWritten(history: RouterHistory): RouterHistory {
  const { replace } = history;
  history.replace = (href, state, options) => {
    if (options?.ignoreBlocker) history.notify({ type: 'REPLACE' });
    else replace(href, state, options);
  };
  return history;
}

/** What the router keeps of its own in the state of an entry. */
const ROUTERS_OWN = ['key', '__TSR_key', '__TSR_index'];

/**
 * Where `history` is, as a frame is told it: each move has the next number. The page was loaded at the entry that it
 * is at now, `again` as by F5, or opened there.
 */
export function placesOf(history: RouterHistory, again: boolean): { loadedAt: number; placeNow: () => Place } {
  let move = 0;
  let arrival: Arrival = again ? 'reloaded' : 'opened';
  let { __TSR_key: at } = history.location.state;
  history.subscribe(({ location, action }) => {
    // Where it is the same entry, nobody has moved.
    if (location.state.__TSR_key === at) return;
    at = location.state.__TSR_key;
    move += 1;
    arrival = action.type === 'PUSH' || action.type === 'REPLACE' ? 'moved' : 'returned';
  });
  return {
    loadedAt: history.location.state.__TSR_index,
    placeNow: () => {
      const { href, state } = history.location;
      const note = Object.fromEntries(Object.entries(state).filter(([name]) => !ROUTERS_OWN.includes(name)));
      return { move, href, note, key: state.__TSR_key!, index: state.__TSR_index, arrival };
    },
  };
}

export const browserHistory = keptAsWritten(createBrowserHistory());

const navigations = performance.getEntriesByType('navigation') as PerformanceNavigationTiming[];

export const { loadedAt, placeNow } = placesOf(browserHistory, navigations.at(0)?.type === 'reload');

/** The path that the page is at. */
export const usePath = (): string => useSyncExternalStore(browserHistory.subscribe, () => browserHistory.location.pathname);
