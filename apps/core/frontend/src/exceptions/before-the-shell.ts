/**
 * What the browser kept for Pilot before this page was Pilot's own, in the entry `pilot` of its storage, which is today's
 * app's: the theme and the size, whether the person was offered this browser's notifications, and whose those are. They
 * are this page's now, and come over once, as it first opens in a browser. So nobody finds another theme, is offered the
 * notifications again or sees them off. What else the entry holds stays today's app's.
 */

const BEFORE = 'pilot';
const TAKEN = ['theme', 'size', 'notificationsOffered', 'subscribedFor'];

/** Puts them into the page's own entry, by its key, where it has none yet. */
export function takeWhatWasKept(own: string): void {
  if (localStorage.getItem(own) !== null) return;
  const kept = JSON.parse(localStorage.getItem(BEFORE) ?? '{}') as Record<string, unknown>;
  const taken = Object.entries(kept).filter(([field]) => TAKEN.includes(field));
  if (taken.length > 0) localStorage.setItem(own, JSON.stringify(Object.fromEntries(taken)));
}
