/**
 * A press on an entry of the navigation that the page isn't in: it leads to where the person was in the entry last,
 * unless the entry's app has a way of its own (F175.6 has today's), which its frame is asked for first. Nothing here
 * knows why an app has one.
 */

import { useRef } from 'react';
import type { RouterHistory } from '@tanstack/react-router';
import type { Way } from 'pilot-core-frame';
import type { Frames } from '@/hooks/use-frames';
import { browserHistory, placeNow } from '@/lib/address';
import type { Entry } from '@/lib/apps';
import { lastPlaceIn } from '@/lib/last-places';

/**
 * Goes `way`, an app's, which is `shown` or not, or without one to the address `last`. What an app that isn't shown
 * says of the entry that is there, to take its place or to go back from it, would be said of another app's: that one
 * stays, and the app is gone to.
 */
export function goBy(history: RouterHistory, way: Way | undefined, shown: boolean, last: string): void {
  if (way === undefined || (way === 'back' && !shown)) history.push(last, {});
  else if (way === 'back') history.back();
  else if (way.adds || !shown) history.push(way.href, { note: way.note });
  else history.replace(way.href, { note: way.note });
}

export function useEntryPress({ all, shown }: Frames): (entry: Entry) => Promise<void> {
  const newest = useRef(0);
  return async (entry) => {
    newest.current += 1;
    const press = newest.current;
    const { move } = placeNow();
    const frame = all.find(({ app }) => app.entries.includes(entry));
    const way = await frame?.page?.askWay(entry.address);
    // The person has gone on while the app was asked, by Back or by another press.
    if (press !== newest.current || move !== placeNow().move) return;
    goBy(browserHistory, way, frame === shown, lastPlaceIn(entry));
  };
}
