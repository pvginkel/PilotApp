/**
 * The phone (F98.3): a window under 744 px, or a screen under 600 px either way, so that a phone on
 * its side stays one and a desktop window takes the phone's layout only below 744 px. The query is
 * every phone rule's: a stylesheet's, the `phone:` variant's (theme.css) and that of a page's
 * `theme-color`s; off a phone is its negation, never a width of its own.
 */

import { useSyncExternalStore } from 'react';

let query: MediaQueryList | undefined;
const phone = (): MediaQueryList => (query ??= window.matchMedia('(max-width: 743px), (max-device-width: 599px), (max-device-height: 599px)'));

/** Calls `listener` whenever a window crosses the query, either way; returns its removal. */
export function onPhoneChange(listener: () => void): () => void {
  phone().addEventListener('change', listener);
  return () => phone().removeEventListener('change', listener);
}

export const isPhone = (): boolean => phone().matches;

export function usePhone(): boolean {
  return useSyncExternalStore(onPhoneChange, isPhone);
}
