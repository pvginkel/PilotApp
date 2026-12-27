/**
 * A press on a link of Pilot's, or on a quote, lands on its thing however often it is pressed
 * (F185.6, F186.5): it marks the entry it goes to in the browser's history with its press, later
 * than every press before it, a reloaded page's included, and a landing goes to its thing again at
 * a later press than the one it last went at. The bar's rewrite to the thing's link carries the
 * press, and Back and Forward come to a press no later, so that neither lands again.
 */

import { useState } from 'react';

declare module '@tanstack/react-router' {
  interface HistoryState {
    /** The press that went to the entry's address, by its mark. */
    press?: number;
  }
}

/** The last press's mark. */
let last = 0;

/**
 * The state of the entry a press goes to: its mark, the clock's time, later than the last press's.
 * A `<Link>` takes the function itself as its `state`, so that the mark is taken at the press.
 */
export function pressed(): { press: number } {
  // eslint-disable-next-line no-restricted-properties -- a real timestamp: the press's time, later than a reloaded page's presses
  last = Math.max(Date.now(), last + 1);
  return { press: last };
}

/** What a landing has gone to: its thing's key, none while its address names none, and the latest press it went at. */
class Reached {
  private key: string | null = null;
  private press = 0;

  /** Whether `key`, at its entry's press, is gone to already: the same key, at no later press. */
  has(key: string | null, press: number | undefined): boolean {
    return key === this.key && (press ?? 0) <= this.press;
  }

  /** `key` is gone to at its entry's press, or the address names none. */
  set(key: string | null, press: number | undefined): void {
    this.key = key;
    this.press = Math.max(this.press, press ?? 0);
  }
}

/** What a landing has gone to, kept as long as the component that lands. */
export function useReached(): Reached {
  return useState(() => new Reached())[0];
}
