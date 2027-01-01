/**
 * Whether a phone's keyboard is up (F175.5), which this page alone can tell: the window that shrinks for one is its own
 * (index.html's `interactive-widget=resizes-content`), and an app in a frame hears it from here. It is up where the window
 * stands more than a keyboard's least height under the tallest it has stood at its width, and a text field had the focus
 * as it dropped or took it since, this page's or that of the app that shows. It stays up until the window grows back: a
 * tap that takes the focus off the field lands before the keyboard goes, on the page as it stood. Each width is a way the
 * phone is held, so turning it keeps each way's tallest.
 */

import { told, type Told } from 'pilot-core-frame';
import { pageIn, shownFrame } from '@/lib/app-frames';
import { isTypedOn } from '@/lib/text-fields';

/** The least a keyboard takes off the window's height, in the window's pixels. */
const KEYBOARD = 150;

/** The tallest the window has stood at each width. */
const tallest = new Map<number, number>();

const { tell, ...up } = told(false);

export const keyboardUp: Told<boolean> = up;

function isTyping(): boolean {
  const app = pageIn(shownFrame());
  return isTypedOn(document) || (app !== null && isTypedOn(app));
}

function look(): void {
  const { innerWidth: width, innerHeight: height } = window;
  const most = Math.max(tallest.get(width) ?? 0, height);
  tallest.set(width, most);
  tell(most - height > KEYBOARD && (up.read() || isTyping()));
}

function hearFocusOn(page: Window): void {
  page.addEventListener('focusin', look);
  page.addEventListener('focusout', look);
}

/** Looks from here on at each change of the window's size and of the focus; runs once, before the first render. */
export function startKeyboard(): void {
  window.addEventListener('resize', look);
  hearFocusOn(window);
  look();
}

/**
 * Hears, for as long as the page in a frame is there, of the focus on it as on this page, and looks at once, since a
 * field of its own may have taken it before. Of a frame inside it nothing tells, and it is looked at with the rest.
 */
export function hearTypingOn(frame: Window): void {
  hearFocusOn(frame);
  look();
}
