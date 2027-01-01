/**
 * Keeps a list on a phone where the person scrolled it to, the home's or Chat's, while its box gets taller and
 * shorter again: the shell's parts over and under it go as a view covers it, and come back a moment after it
 * shows again (`use-shell-parts.ts`). The browser moves a list near its end with the taller box, and leaves it
 * there.
 */

import { useEffect, type RefObject } from 'react';
import { hasSize, SizeObserver } from 'pilot-ui';

/** `kept` off a phone false, where the list's box goes by its window alone. */
export function useListPlace(list: RefObject<HTMLElement | null>, kept = true): void {
  useEffect(() => {
    if (!kept) return undefined;
    const box = list.current!;
    let place = box.scrollTop;
    const scrolled = () => {
      if (!hasSize(box)) return;
      const end = box.scrollHeight - box.clientHeight;
      // At the end of the taller box the browser put it there, and the person is still at the place past that.
      if (place <= end || box.scrollTop < end - 1) place = box.scrollTop;
    };
    const sized = new SizeObserver(() => {
      if (box.scrollTop < place) box.scrollTop = place;
    });
    sized.observe(box);
    box.addEventListener('scroll', scrolled, { passive: true });
    return () => {
      sized.disconnect();
      box.removeEventListener('scroll', scrolled);
    };
  }, [list, kept]);
}
