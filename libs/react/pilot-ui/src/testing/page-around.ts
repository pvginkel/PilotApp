/**
 * The page around the test's own, which stands in a frame of Vitest's as an app's page does in the shell's: a bar there,
 * over the top of the window, until the test ends, with words that take no press, a button and a toast.
 */

import { onTestFinished } from 'vitest';
import { commands } from 'vitest/browser';
import type {} from './settings.js';

const PARTS = `
  <span>Pilot</span>
  <button type="button">Chat</button>
  <div data-toast-id="rain" tabindex="0">Rain at noon <button type="button">Close</button></div>
`;

/** The bar's parts, by their words. */
type Words = 'Pilot' | 'Chat' | 'Rain at noon' | 'Close';

export function barAround() {
  const { document: around } = window.parent;
  const bar = around.createElement('div');
  bar.style.cssText = 'position: fixed; inset: 0 0 auto; z-index: 9999; display: flex; gap: 40px; height: 60px; background: white';
  bar.innerHTML = PARTS;
  const pressed: string[] = [];
  const part = (words: Words) => [...bar.querySelectorAll<HTMLElement>('span, button, div')].find(({ firstChild }) => firstChild!.textContent!.trim() === words)!;
  bar.addEventListener('click', ({ target }) => pressed.push((target as Element).firstChild!.textContent!.trim()));
  around.body.prepend(bar);
  onTestFinished(() => bar.remove());
  return {
    part,
    /** The mouse pressed on a part of it. */
    press: (words: Words): Promise<void> => {
      const { left, top, height } = part(words).getBoundingClientRect();
      return commands.pressAt({ x: left + 5, y: top + height / 2 });
    },
    /** What heard a press there, in turn. */
    pressed,
  };
}
