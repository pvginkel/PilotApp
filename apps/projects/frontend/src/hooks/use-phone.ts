/**
 * The phone (F98.3): a window under 744 px, or a screen under 600 px either way, so that a phone on
 * its side stays one and a desktop window takes the phone's layout only below 744 px. Where a
 * screen whose phone use differs shows its own phone component, under the same address
 * (design/ui-conventions.md, "Phone layout"). The query is every phone rule's: the stylesheets',
 * the `phone:` variant's (pilot-ui's theme.css) and the `theme-color`s' (index.html); off a phone is its
 * negation, never a width of its own.
 */

import { useSyncExternalStore } from 'react';

const phone = window.matchMedia('(max-width: 743px), (max-device-width: 599px), (max-device-height: 599px)');

/** Calls `listener` whenever a window crosses the query, either way; returns its removal. */
export function onPhoneChange(listener: () => void): () => void {
  phone.addEventListener('change', listener);
  return () => phone.removeEventListener('change', listener);
}

export const isPhone = (): boolean => phone.matches;

export function usePhone(): boolean {
  return useSyncExternalStore(onPhoneChange, isPhone);
}
