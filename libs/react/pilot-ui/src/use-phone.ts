/**
 * The phone (F98.3): a window under 744 px, or a screen under 600 px either way, so that a phone on
 * its side stays one and a desktop window takes the phone's layout only below 744 px. The query is
 * every phone rule's: a stylesheet's, the `phone:` variant's (theme.css) and that of a page's
 * `theme-color`s; off a phone is its negation, never a width of its own.
 */

import { useSyncExternalStore } from 'react';

let query: MediaQueryList | undefined;
const listeners = new Set<() => void>();

/**
 * All hear of a change in one go. Each with a listener of its own at the browser, React would draw anew between two of
 * them, and a part of the page would go by the new width while what it stands in still goes by the old one.
 */
function phone(): MediaQueryList {
  if (query === undefined) {
    query = window.matchMedia('(max-width: 743px), (max-device-width: 599px), (max-device-height: 599px)');
    query.addEventListener('change', () => listeners.forEach((listener) => listener()));
  }
  return query;
}

/** Calls `listener` whenever a window crosses the query, either way; returns its removal. */
export function onPhoneChange(listener: () => void): () => void {
  phone();
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

export const isPhone = (): boolean => phone().matches;

export function usePhone(): boolean {
  return useSyncExternalStore(onPhoneChange, isPhone);
}
