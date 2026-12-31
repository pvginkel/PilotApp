/**
 * Where the focus is while nothing of the page's own is open (D475): in the app's frame that shows, so that the next key
 * acts in the app, or in the page's own screen where that shows, since a hidden frame would go on getting the keys.
 *
 * It goes there as another screen shows, as the last menu, popover or dialog of the page's own closes, and as a press on
 * the page's own parts is over, which took it out of the frame. Each time that is once the page has done with it, as a
 * menu gives it back to its button and a dialog to what had it before. Whoever comes to the page's own parts by the
 * keyboard keeps it there.
 */

import { useEffect, type RefObject } from 'react';
import { focusLost, useAnythingOpen } from 'pilot-ui';

/** The app's frame that can be seen, by its looks (app-frame.tsx); none while the page's own screen shows. */
const frameIn = (screen: HTMLElement) => screen.querySelector<HTMLIFrameElement>('.app-frame:not(.opening, .away)');

/** `screen` holds the frames and the page's own screen, and `showing` says which of them shows, by a word of its own. */
export function useFocusPlace(screen: RefObject<HTMLElement | null>, showing: string): void {
  const open = useAnythingOpen();
  useEffect(() => {
    if (open) return undefined;
    let timer: ReturnType<typeof setTimeout>;
    const give = () => {
      const frame = frameIn(screen.current!);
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
    soon();
    window.addEventListener('mouseup', soon, true);
    return () => {
      clearTimeout(timer);
      window.removeEventListener('mouseup', soon, true);
    };
  }, [screen, showing, open]);
}
