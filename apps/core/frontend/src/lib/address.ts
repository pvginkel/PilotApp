/**
 * The address bar and the browser's history, which are the page's alone: no app's frame has a part in either. An
 * address in it is an app's or one of the page's own, and is kept as it was written, since what is in an app's
 * means something to that app alone. The note that an app keeps at an entry is as much its own: it goes along with
 * the entry, and nothing here looks into it.
 *
 * The page moves by itself, as at a press on an entry of the navigation, and so does the person, by Back. Each such
 * move has a number, and the frame that shows is told. A move in a frame comes with the number that the frame knew
 * last, and is dropped where that isn't the newest: the person has gone on since, and the frame hears where to. A
 * frame that is hidden is told of none, so nothing that it asks for is done.
 */

import { useSyncExternalStore } from 'react';
import { createBrowserHistory, type RouterHistory } from '@tanstack/react-router';
import { keptAsWritten, type Arrival, type Link, type Move, type Note, type Place, type Step } from 'pilot-core-frame';
import { ulid } from 'ulid';

declare module '@tanstack/react-router' {
  interface HistoryState {
    /** What an app keeps at the entry; none where no app has written to it. */
    note?: Note;
    /** The address was typed into the open page, and nothing has been written there since. */
    typed?: true;
    /** On a phone, the entry of a screen of the page's own lies on one of the home's, which Back shows (use-over-home.ts). */
    overHome?: true;
  }
}

/**
 * The browser's history, for the page's router. An address that is typed into the open page is an entry that the
 * browser adds by itself, with no name and no index, by which the router would take it for the first of all: it gets
 * both here, and says that it was typed until the page is loaded at it.
 */
export function historyOfBrowser(): RouterHistory {
  // The browser's own: the router's, from below on, has whoever listens to it hear of a write.
  const write = window.history.replaceState.bind(window.history);
  const { typed, ...loaded } = (window.history.state ?? {}) as { typed?: true };
  if (typed) write(loaded, '');

  const name = () => {
    if (window.history.state !== null) return;
    const key = ulid();
    write({ key, __TSR_key: key, __TSR_index: history.location.state.__TSR_index + 1, typed: true }, '');
  };
  // Before the router's own listener, which reads the entry at the same event.
  window.addEventListener('popstate', name);
  const history = keptAsWritten(createBrowserHistory());
  const { destroy } = history;
  history.destroy = () => {
    window.removeEventListener('popstate', name);
    destroy();
  };
  return history;
}

interface Places {
  /** The index of the entry that the page was loaded at. */
  loadedAt: number;
  /** Where the page is, as a frame is told it: the same until somebody moves. */
  placeNow: () => Place;
  /** What a frame asks of the browser's history, each dropped where the frame knew an older move than the last. */
  move: (move: Move) => void;
  go: (step: Step) => void;
  follow: (link: Link) => void;
}

/** The places of the browser's `history` from here on; `arrival` says how the person came to the one that it is at. */
export function placesOf(history: RouterHistory, arrival: Arrival): Places {
  const at = (move: number, arrival: Arrival): Place => {
    const { href, state } = history.location;
    return { move, href, note: state.note ?? {}, key: state.__TSR_key!, index: state.__TSR_index, arrival };
  };
  let place = at(0, arrival);
  const loadedAt = place.index;
  history.subscribe(({ location: { state }, action }) => {
    // Where it is the same entry, nobody has moved.
    if (state.__TSR_key === place.key) return;
    const written = action.type === 'PUSH' || action.type === 'REPLACE';
    place = at(place.move + 1, state.typed ? 'typed' : written ? 'moved' : 'returned');
  });
  return {
    loadedAt,
    placeNow: () => place,
    move: ({ known, adds, href, note, key }) => {
      if (known !== place.move) return;
      // The frame is there already, so the page has not moved it, and the number stays.
      place = { move: known, href, note, key, index: place.index + (adds ? 1 : 0), arrival: 'moved' };
      const state = { note, key, __TSR_key: key, __TSR_index: place.index };
      if (adds) window.history.pushState(state, '', href);
      else window.history.replaceState(state, '', href);
    },
    go: ({ known, entries }) => {
      if (known === place.move) history.go(entries);
    },
    follow: ({ known, adds, href }) => {
      if (known !== place.move) return;
      if (adds) history.push(href, {});
      else history.replace(href, {});
    },
  };
}

export const browserHistory = historyOfBrowser();

/** How the person came to the page, by how the browser loaded it. */
const LOADED: Record<NavigationTimingType, Arrival> = { navigate: 'opened', prerender: 'opened', reload: 'reloaded', back_forward: 'returned' };

// A page whose clock a browser test stops has no entry.
const load = performance.getEntriesByType('navigation').at(0) as PerformanceNavigationTiming | undefined;

export const { loadedAt, placeNow, move, go, follow } = placesOf(browserHistory, LOADED[load?.type ?? 'navigate']);

/** Where the page is, anew at each move, one in a frame too. */
export const usePlace = (): Place => useSyncExternalStore(browserHistory.subscribe, placeNow);
