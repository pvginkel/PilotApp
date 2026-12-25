/**
 * Where a box of a view tab is scrolled to, kept with the tab in the browser (F161.1, F160.10), each box
 * its own (`KeptScroll`): the ref of the box, which sets it back to where the tab was left, down and
 * sideways, as its view is drawn, the view growing to it, until the person scrolls it. Where it is
 * scrolled to is kept a moment after a scroll, and as the box or the tab leaves the screen.
 *
 * A box that shows one thing after another, as the drawer does, says which, `shows`: where the tab was
 * left is that of what it shows as the tab comes to hand, anything else starts at its top, and what it
 * showed before while the tab is at hand stands where it was left.
 */

import { useCallback, useState, type RefCallback } from 'react';
import { keepScroll, scrollOf, type ScrollBox } from '@/hooks/use-view-tabs';
import { UNSCROLLED, type Spot } from '@/lib/browser-state';

const TOP: Spot = UNSCROLLED.table;

const same = (one: Spot, other: Spot) => one.top === other.top && one.left === other.left;

/** A box whose scroll is kept. */
export interface KeptBox {
  /** The ref of the box. */
  scrollRef: RefCallback<HTMLElement>;
  /** The tab comes to hand on what the box shows, which is set back to where it was scrolled to. */
  comesBack: boolean;
}

/** `shows` '' for a box that always shows the same; null while the box is closed, and undefined until the page can tell. */
export function useKeptScroll(id: string, box: ScrollBox, shows: string | null | undefined): KeptBox {
  // What it showed as the tab came to hand, and where each thing shown since was left.
  const [first, setFirst] = useState(shows);
  if (first === undefined && shows !== undefined) setFirst(shows);
  const [left] = useState(() => new Map<string | null | undefined, Spot>());
  const scrollRef = useCallback(
    (element: HTMLElement) => {
      const at = (): Spot => ({ top: element.scrollTop, left: element.scrollLeft });
      const to = left.get(shows) ?? (shows === first ? scrollOf(id, box) : TOP);
      let owed = to.top > 0 || to.left > 0;
      let set: Spot | null = null;
      let last = to;
      const restore = () => {
        element.scrollTop = to.top;
        element.scrollLeft = to.left;
        set = at();
        owed = owed && !same(set, to);
      };
      restore();
      const growing = new ResizeObserver(() => {
        if (owed) restore();
      });
      for (const child of element.children) growing.observe(child);
      let timer: ReturnType<typeof setTimeout> | undefined;
      const onScroll = () => {
        last = at();
        if (set === null || !same(last, set)) owed = false;
        clearTimeout(timer);
        timer = setTimeout(() => keepScroll(id, box, last), 200);
      };
      element.addEventListener('scroll', onScroll, { passive: true });
      return () => {
        growing.disconnect();
        element.removeEventListener('scroll', onScroll);
        clearTimeout(timer);
        left.set(shows, last);
        keepScroll(id, box, last);
      };
    },
    [id, box, shows, first, left],
  );
  return { scrollRef, comesBack: shows != null && shows === first && !left.has(shows) && scrollOf(id, box).top > 0 };
}
