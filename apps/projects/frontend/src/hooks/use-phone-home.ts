/**
 * The phone's home (F98.5, F98.6), the bare address's, is the entry in the browser's history
 * under every other screen of the app's that a phone shows: a project's and a new project's lie on
 * its entry, which Back from their first entry shows, never the screen before, and which the head's
 * arrow goes back to. What opens from the home says so in its entry (`overHome`); a screen's first
 * entry that does not — its address reached cold, a notification's link among them, a link from
 * another project, a window narrowed to a phone's width — has the home's entry put under it.
 */

import type { HistoryState, RouterHistory } from '@tanstack/react-router';
import type { ListView } from '@/hooks/use-projects';

declare module '@tanstack/react-router' {
  interface HistoryState {
    /** The entry lies on the phone's home's, which Back shows. */
    overHome?: boolean;
    /** At the home's address, the view pushed over the home: Finished's or Archived's (F128.2). */
    homeView?: ListView;
  }
}

/** The state of an entry opened from the home. */
export const OVER_HOME: HistoryState = { overHome: true };

/** Puts the home's entry in the place of the entry showing, and pushes `entries` over it, bottom to top. */
export function putHomeUnder(history: RouterHistory, entries: { href: string; state: HistoryState }[]): void {
  history.replace('/', {});
  for (const { href, state } of entries) {
    // The browser takes both a microtask later, as one entry, unless the first is taken now.
    history.flush();
    history.push(href, state);
  }
}
