/**
 * The one width of the project list and Chat's list off a phone (F175.7): kept in the browser (F133),
 * 300 px until set, drawn from `LIST_LEAST` to half the window, a width held in for want of room
 * staying kept as it was. Either list's divider sets it (`ListDivider`), and the frame puts it on the
 * page as `--tabs` (`usePageListWidth`), which the project list, its drawer at the narrow width and
 * Chat's list read (shell.css, chats.css).
 */

import { useLayoutEffect, useSyncExternalStore } from 'react';
import { SIZES, useSize } from 'pilot-ui';
import { heldWidth } from '@/hooks/use-drag-line';
import { useBrowserState } from '@/lib/browser-state';
import { SIZE } from '@/lib/look';

export const LIST_LEAST = 240;

function subscribe(listener: () => void): () => void {
  window.addEventListener('resize', listener);
  return () => window.removeEventListener('resize', listener);
}

/** The widest the lists stand: half the window, in the page's pixels at the step it stands at, which a pick changes with no `resize`. */
export function useListMost(): number {
  const [step] = useSize(SIZE);
  const room = useSyncExternalStore(subscribe, () => window.innerWidth);
  return Math.floor(room / SIZES[step] / 2);
}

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
