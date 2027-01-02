/**
 * The page around this one, where this page stands in a frame of another of Pilot's, as an app's does in the shell's
 * (D453, D505). A press there is one beside whatever is open here, and a modal dialog here lies over that page too, which
 * is told of it. A page in no frame has none, and nothing here does anything in it.
 *
 * Such a press takes the focus out of this page, which its window hears of, but that doesn't say enough. The window hears
 * the same at a press on a toast there, as somebody goes to another program, where a form that is open has to be there
 * still, and as they leave the page by the keyboard. What has the focus there instead isn't known yet at that moment, and
 * a tap is over once it is. So this page listens for the press itself, in the page around, while something is open.
 */

import { flushSync } from 'react-dom';

/**
 * Calls `close` at each press in the page around but one on a toast of its, for what closes at a press outside it, until
 * what this returns is called. The press does there what it does, since nothing here can take it.
 */
export function onPressAround(close: () => void): () => void {
  if (window.parent === window) return () => {};
  const { document: around } = window.parent;
  const press = ({ target }: PointerEvent) => {
    if ((target as Element).closest('[data-toast-id]') !== null) return;
    // At once, since what closes gives the focus back in this page, and later would take it out of what was pressed.
    flushSync(close);
  };
  // Whatever hears it there first.
  around.addEventListener('pointerdown', press, true);
  return () => around.removeEventListener('pointerdown', press, true);
}

/** Tells the page around that a modal dialog is open here, and calls `pressedBeside` at a press there; returns the dialog's end. */
type TellDialog = (pressedBeside: () => void) => () => void;

let tellDialog: TellDialog = () => () => {};

/** From here on the page around is told of each modal dialog of this page's, which lies over both; runs once, before the first render. */
export function shareDialogs(tell: TellDialog): void {
  tellDialog = tell;
}

/** A modal dialog is open here until what this returns is called. `close` is what a press beside it does. */
export const dialogAround = (close: () => void): (() => void) => tellDialog(close);
