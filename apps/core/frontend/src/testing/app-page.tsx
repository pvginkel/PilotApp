/**
 * A page in a frame, for a test of what this page does about one: plain HTML, a field and a button, and no app with a
 * connection, which only the browser suite has (tests/tiny-app).
 */

import { expect } from 'vitest';
import type { Locator } from 'vitest/browser';

export function AppPage({ className = 'app-frame' }: { className?: string }) {
  return <iframe title="Harbour" className={className} srcDoc="<input aria-label='Words'><button style='position: fixed; inset: 100px'>Set sail</button>" />;
}

/** The page in the frame, once it is there, with the keys and the presses that it hears from then on. */
export async function insideOf(frame: Locator) {
  const element = frame.element() as HTMLIFrameElement;
  await expect.poll(() => element.contentDocument?.querySelector('button')).toBeTruthy();
  const inside = element.contentDocument!;
  const heard: string[] = [];
  for (const type of ['pointerdown', 'pointerup', 'mousedown', 'mouseup', 'click', 'contextmenu', 'touchstart']) {
    element.contentWindow!.addEventListener(type, () => heard.push(type), true);
  }
  return { element, window: element.contentWindow!, field: inside.querySelector('input')!, button: inside.querySelector('button')!, heard };
}
