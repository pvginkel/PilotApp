/**
 * On a phone a screen of the page's own lies over the home (F98.5), which Back from it shows, as its arrow does. What
 * opens from the home's head says so in its entry. One whose entry doesn't, as its address was opened cold or a window
 * was narrowed to a phone's width at it, has an entry of the home's put under it. That is the first of the navigation,
 * where the bare address leads too.
 */

import { useLayoutEffect } from 'react';
import type { HistoryState } from '@tanstack/react-router';
import { browserHistory } from '@/lib/address';
import { ENTRIES } from '@/lib/apps';

/** The state of an entry that lies on the home's. */
export const OVER_HOME: HistoryState = { overHome: true };

export function useOverHome(phone: boolean): void {
  useLayoutEffect(() => {
    const { href, state } = browserHistory.location;
    if (!phone || state.overHome) return;
    browserHistory.replace(ENTRIES[0].address, {});
    // The browser takes both a microtask later, as one entry, unless the first is taken now.
    browserHistory.flush();
    browserHistory.push(href, OVER_HOME);
  }, [phone]);
}
