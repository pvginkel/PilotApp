/**
 * The focus that something has from the start, as the field of a new project, in a page that opens out of view: nothing in
 * it can take the focus before the shell first shows its frame (pilot-core-frame's connect.ts), so it is given then.
 */

import type { Told } from 'pilot-core-frame';

let heldBack = false;
let asked: (() => void) | null = null;

/** Holds the focus back in a page that isn't `shown` as it opens, until it is. */
export function holdFirstFocus({ read, onChange }: Told<boolean>): void {
  if (read()) return;
  heldBack = true;
  const stop = onChange(() => {
    stop();
    heldBack = false;
    asked?.();
    asked = null;
  });
}

/** Has `give` give the focus: at once, or as the page is first shown, where the last who asked has it. */
export function giveFocus(give: () => void): void {
  if (heldBack) asked = give;
  else give();
}
