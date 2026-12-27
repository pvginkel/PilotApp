/**
 * Whether a phone's keyboard is up (P-378 §7): the window stands more than a keyboard's least height
 * under the tallest it has stood at its width, the page shrinking for the keyboard (index.html's
 * `interactive-widget=resizes-content`), and a text field had the focus as it dropped or took it
 * since. It stays up until the window grows back: a tap that takes the focus off the field lands
 * before the keyboard goes, on the page as it stood. Each width is a way the phone is held, so
 * turning it keeps each way's tallest.
 */

import { useSyncExternalStore } from 'react';

/** The least a keyboard takes off the window's height, in the window's pixels. */
const KEYBOARD = 150;
/** The input types a keyboard comes up for. */
const TYPED = new Set(['text', 'search', 'email', 'url', 'tel', 'password', 'number']);

/** The tallest the window has stood at each width. */
const tallest = new Map<number, number>();
let up = false;

function typing(): boolean {
  const field = document.activeElement;
  if (field instanceof HTMLInputElement) return TYPED.has(field.type);
  return field instanceof HTMLTextAreaElement || (field instanceof HTMLElement && field.isContentEditable);
}

function read(): void {
  const { innerWidth: width, innerHeight: height } = window;
  const most = Math.max(tallest.get(width) ?? 0, height);
  tallest.set(width, most);
  up = most - height > KEYBOARD && (up || typing());
}

function subscribe(listener: () => void): () => void {
  const heard = () => {
    read();
    listener();
  };
  read();
  window.addEventListener('resize', heard);
  document.addEventListener('focusin', heard);
  document.addEventListener('focusout', heard);
  return () => {
    window.removeEventListener('resize', heard);
    document.removeEventListener('focusin', heard);
    document.removeEventListener('focusout', heard);
  };
}

export function useKeyboardUp(): boolean {
  return useSyncExternalStore(subscribe, () => up);
}
