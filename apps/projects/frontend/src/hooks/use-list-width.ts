/**
 * The one width of the project list and Chat's list off a phone (F175.7): kept in the browser (F133),
 * 300 px until set, drawn from `LIST_LEAST` to half the window, a width held in for want of room
 * staying kept as it was. Either list's divider sets it (`ListDivider`), and the frame puts it on the
 * page as `--tabs` (`usePageListWidth`), which the project list, its drawer at the narrow width and
 * Chat's list read (shell.css, chats.css).
 */

import { useLayoutEffect, useSyncExternalStore } from 'react';
import { cssPx, hasSize } from 'pilot-ui';
import { heldWidth } from '@/hooks/use-drag-line';
import { useBrowserState } from '@/lib/browser-state';

export const LIST_LEAST = 240;

/** Hears of another window, and of another size of the UI, which is on the page's root (pilot-ui's zoom.ts) and fires no `resize`. */
function subscribe(listener: () => void): () => void {
  const sized = new MutationObserver(listener);
  sized.observe(document.documentElement, { attributeFilter: ['style'] });
  window.addEventListener('resize', listener);
  return () => {
    sized.disconnect();
    window.removeEventListener('resize', listener);
  };
}

let most = 0;

/** Half the window, in the page's pixels; what it was last in a page that is hidden, whose window has no width. */
function half(): number {
  if (hasSize(document.documentElement)) most = Math.floor(cssPx(window.innerWidth) / 2);
  return most;
}

/** The widest the lists stand. */
export const useListMost = (): number => useSyncExternalStore(subscribe, half);

/** Puts the lists' width on the page, as `--tabs`. */
export function usePageListWidth(): void {
  const kept = useBrowserState().listWidth;
  const width = heldWidth(kept, LIST_LEAST, useListMost());
  useLayoutEffect(() => {
    const root = document.documentElement;
    root.style.setProperty('--tabs', `${width}px`);
    return () => {
      root.style.removeProperty('--tabs');
    };
  }, [width]);
}
