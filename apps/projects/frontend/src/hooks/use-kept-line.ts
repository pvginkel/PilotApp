/**
 * A line of a scrolling transcript kept where it stands in the view while what stands above it
 * grows: a chat loaded above by "Load previous", whose records land after the click, or the
 * message *In the chat* went to (project-chat.tsx). The line is one of
 * the things standing in the transcript's wrapper, or something inside one. Each change of the
 * wrapper's size moves the scroll by as much as the line moved. The reader's own input lets go of
 * it, and so does a view pinned to its end again, where the end rules. In a page that is hidden nothing
 * stands anywhere: the line is where it was as the page is shown, and one to keep from then on is taken
 * where it stands then.
 */

import { useCallback, useEffect, useRef, type RefObject } from 'react';
import { BAR_PRESS, cssPx, onceSized, SizeObserver } from 'pilot-ui';

/** The reader's own input, a press on the drawn bar among it. */
const READER = ['wheel', 'touchstart', 'pointerdown', 'keydown', BAR_PRESS] as const;

interface KeptLine {
  /** Keeps the element where it stands now; `null` lets go of the one kept. */
  keep: (element: Element | null) => void;
  /** Keeps what stands at the top of the view, a button of the wrapper's own left out. */
  keepTop: () => void;
}

export function useKeptLine(containerRef: RefObject<HTMLDivElement | null>, wrapperRef: RefObject<HTMLDivElement | null>, stuck: boolean): KeptLine {
  const kept = useRef<{ element: Element; top: number } | null>(null);
  // Calls off the line that is to be taken as the page is shown.
  const letGo = useRef(() => {});
  const release = useCallback(() => {
    letGo.current();
    kept.current = null;
  }, []);

  useEffect(() => {
    const box = containerRef.current!;
    const observer = new SizeObserver(() => {
      const held = kept.current;
      if (held === null) return;
      if (!held.element.isConnected) {
        kept.current = null;
        return;
      }
      const moved = cssPx(held.element.getBoundingClientRect().top - box.getBoundingClientRect().top) - held.top;
      if (Math.abs(moved) >= 1) box.scrollTop += moved;
    });
    observer.observe(wrapperRef.current!);
    for (const event of READER) box.addEventListener(event, release, { passive: true });
    return () => {
      observer.disconnect();
      for (const event of READER) box.removeEventListener(event, release);
    };
  }, [containerRef, wrapperRef, release]);

  useEffect(() => {
    if (stuck) release();
  }, [stuck, release]);

  const keep = useCallback(
    (element: Element | null) => {
      release();
      const box = containerRef.current;
      if (element === null || box === null) return;
      letGo.current = onceSized(box, () => {
        kept.current = { element, top: cssPx(element.getBoundingClientRect().top - box.getBoundingClientRect().top) };
      });
    },
    [containerRef, release],
  );
  const keepTop = useCallback(() => {
    const box = containerRef.current;
    const standing = wrapperRef.current;
    if (box === null || standing === null) return;
    const top = box.getBoundingClientRect().top;
    keep([...standing.children].find((child) => child.tagName !== 'BUTTON' && child.getBoundingClientRect().bottom > top) ?? null);
  }, [containerRef, wrapperRef, keep]);

  return { keep, keepTop };
}
