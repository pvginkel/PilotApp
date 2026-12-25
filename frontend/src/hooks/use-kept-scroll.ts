/**
 * Where a box of a view tab is scrolled to, kept with the tab in the browser (F161.1, F160.10), each box
 * its own (`KeptScroll`): the ref of the box, which sets it back to where the tab was left, down and
 * sideways, as its view is drawn, the view growing to it, until the person scrolls it. Where it is
 * scrolled to is kept a moment after a scroll, and as the box or the tab leaves the screen.
 */

import { useCallback, type RefCallback } from 'react';
import { keepScroll, scrollOf, type ScrollBox } from '@/hooks/use-view-tabs';
import type { Spot } from '@/lib/browser-state';

const same = (one: Spot, other: Spot) => one.top === other.top && one.left === other.left;

export function useKeptScroll(id: string, box: ScrollBox): RefCallback<HTMLElement> {
  return useCallback(
    (element: HTMLElement) => {
      const at = (): Spot => ({ top: element.scrollTop, left: element.scrollLeft });
      const kept = scrollOf(id, box);
      let owed = kept.top > 0 || kept.left > 0;
      let set: Spot | null = null;
      let last = kept;
      const restore = () => {
        if (!owed) return;
        element.scrollTop = kept.top;
        element.scrollLeft = kept.left;
        set = at();
        owed = !same(set, kept);
      };
      restore();
      const growing = new ResizeObserver(restore);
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
        keepScroll(id, box, last);
      };
    },
    [id, box],
  );
}
