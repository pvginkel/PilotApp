/**
 * Where the focus is while nothing of the page's own is open (D475): in the app's frame that shows, so that the next key
 * acts in the app, or in the page's own screen where that shows, since a hidden frame would go on getting the keys.
 *
 * It goes there as another screen shows, as the last menu, popover or dialog of the page's own closes, and as a press on
 * the page's own parts is over, which took it out of the frame. Each time that is once the page has done with it, as a
 * menu gives it back to its button and a dialog to what had it before.
 *
 * Whoever comes to the page's own parts by the keyboard keeps it there. Where a key opened something from one of them and
 * no press came since, that part has it again as the thing closes, or the one that they went on to meanwhile.
 *
 * Once the part that has it is gone, the app that shows gets it, as with the offer of the notifications, which goes as it
 * is answered, and with a gold badge, which goes a moment after its button let the work go. So it does as the last toast
 * is closed with a key, by which the toasts' list has the focus with nothing in it. Over the page's own screen nothing is
 * given it, and Tab goes on from where the part stood.
 */

import { useEffect, useRef, type RefObject } from 'react';
import { focusLost, useAnythingOpen } from 'pilot-ui';
import { shownFrame } from '@/lib/app-frames';

/** `screen` holds the frames and the page's own screen, and `showing` says which of them shows, by a word of its own. */
export function useFocusPlace(screen: RefObject<HTMLElement | null>, showing: string): void {
  const open = useAnythingOpen();
  // The page's own part that had the focus at the last key, and at the key that opened what is open; none after a press.
  const keyed = useRef<HTMLElement | null>(null);
  const opener = useRef<HTMLElement | null>(null);
  useEffect(() => {
    const byKey = () => {
      keyed.current = partBeside(screen.current!);
    };
    const byPress = () => {
      keyed.current = null;
      opener.current = null;
    };
    window.addEventListener('keydown', byKey, true);
    window.addEventListener('pointerdown', byPress, true);
    return () => {
      window.removeEventListener('keydown', byKey, true);
      window.removeEventListener('pointerdown', byPress, true);
    };
  }, [screen]);
  useEffect(() => {
    if (open) opener.current = keyed.current;
  }, [open]);
  useEffect(() => {
    if (open) return undefined;
    let timer: ReturnType<typeof setTimeout>;
    const give = () => {
      const from = opener.current;
      opener.current = null;
      if (from !== null) {
        if (focusLost() || noToastLeft()) from.focus({ preventScroll: true });
        if (partBeside(screen.current!) !== null) return;
      }
      const frame = shownFrame();
      const { activeElement } = document;
      if (frame) {
        // Given a second time, a frame would take it from the field in it that has it.
        if (activeElement !== frame) frame.focus({ preventScroll: true });
      } else if (focusLost() || activeElement instanceof HTMLIFrameElement) screen.current!.focus({ preventScroll: true });
    };
    const soon = () => {
      clearTimeout(timer);
      timer = setTimeout(give);
    };
    // The browser says nothing as a part is taken out that has the focus.
    let part = partBeside(screen.current!);
    const byFocus = () => {
      part = partBeside(screen.current!);
    };
    const parts = new MutationObserver(() => {
      const gone = part?.isConnected === false && focusLost();
      if ((gone || noToastLeft()) && shownFrame()) soon();
    });
    soon();
    parts.observe(document.body, { childList: true, subtree: true });
    window.addEventListener('focusin', byFocus);
    window.addEventListener('mouseup', soon, true);
    return () => {
      clearTimeout(timer);
      parts.disconnect();
      window.removeEventListener('focusin', byFocus);
      window.removeEventListener('mouseup', soon, true);
    };
  }, [screen, showing, open]);
}

/** The page's own part that has the focus; none while the screen has it, or what lies in there, or nothing to be at. */
function partBeside(screen: HTMLElement): HTMLElement | null {
  const { activeElement } = document;
  return focusLost() || noToastLeft() || screen.contains(activeElement) ? null : (activeElement as HTMLElement);
}

/** The toasts' list has the focus, and no toast is left in it. */
function noToastLeft(): boolean {
  return document.activeElement?.matches('ol:empty') === true;
}
