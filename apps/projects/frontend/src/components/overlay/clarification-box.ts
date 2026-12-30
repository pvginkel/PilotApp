/**
 * Going to the box of Pilot's questions to a registered document's writer and the reply in the
 * overlay's body (F52.2; clarification.tsx), which flashes: at once where the overlay is opened at
 * the box's address, once the box is drawn, in a page that is hidden as that is shown, and on each
 * `goTo`, an asked block's mark in the overlay. The overlay's body and the box take `body` and `box`
 * as their refs. Its effect runs in an ancestor of the body, after the refs under it are attached.
 */

import { useLayoutEffect, useRef } from 'react';
import { smoothly } from 'pilot-ui';
import { goOnceSized, scrollToIn } from '@/components/overlay/scroll-to';
import { useFlashes } from '@/components/timeline/flash';

const BOX = 'clarification';

/** `at` is the document whose box's address it is opened at; null at any other address. */
export function useClarificationBox(at: string | null) {
  const body = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const { fresh, flashed, flash } = useFlashes();
  // It answers the scroll made.
  const goTo = (behavior: ScrollBehavior) => {
    const [scroller, own] = [body.current!, box.current!];
    const scroll = () => scrollToIn(scroller, own, behavior);
    scroll();
    flash(BOX);
    return scroll;
  };
  // The document whose box it was opened at, once gone to.
  const reached = useRef<string | null>(null);
  useLayoutEffect(() => {
    if (at === null) {
      reached.current = null;
      return undefined;
    }
    if (reached.current === at || box.current === null) return undefined;
    return goOnceSized(body.current!, () => {
      reached.current = at;
      return goTo('instant');
    });
  });
  return { body, box, flashing: fresh.has(BOX), onFlashed: () => flashed(BOX), goTo: () => void goTo(smoothly()) };
}
