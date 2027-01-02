/**
 * What is being read in a box that scrolls, held in its place over a page that is hidden and shown again.
 * While the page is in sight the browser holds it itself, as something above it grows or shrinks. A box that
 * is hidden has nothing in a place, and comes back scrolled as far as before, whatever its content became
 * meanwhile.
 *
 * So what stands first in sight is noted while there is a size, `note`, as the box scrolls and as its size
 * or its content's changes, and is put back as the page is shown, `putBack`. It is chosen as the browser
 * chooses its own: the first element that isn't whole out of sight above, and of one that is so in part the
 * first within it. A box at its very top holds nothing, in sight neither.
 */

import { useLayoutEffect, type RefObject } from 'react';
import { cssPx, hasSize, SizeObserver } from 'pilot-ui';

interface Line {
  element: Element;
  /** How far down the box's content it stands. */
  at: number;
}

interface Place {
  /** The first line in sight and what holds it, the innermost first: the next one counts where a line is gone. */
  lines: Line[];
  /** How far the box was scrolled; null once it was scrolled since, by an event that came after the hiding. */
  scrolled: number | null;
}

interface ReadPlace {
  note: () => void;
  putBack: () => void;
}

/** The place of what is read of `content` in `box`; `covered`, what lies over the box's top, in the window's pixels. */
export function readPlace(box: HTMLElement, content: Element, covered: () => number = () => 0): ReadPlace {
  let place: Place | null = null;
  const standsAt = (element: Element) => cssPx(element.getBoundingClientRect().top - box.getBoundingClientRect().top) + box.scrollTop;

  const linesInSight = (): Line[] => {
    const top = box.getBoundingClientRect().top + covered();
    const lines: Line[] = [];
    let within = content;
    for (;;) {
      const first = [...within.children].find((each) => {
        const { bottom, height } = each.getBoundingClientRect();
        return height > 0 && bottom > top;
      });
      if (first === undefined) return lines;
      lines.unshift({ element: first, at: standsAt(first) });
      if (first.getBoundingClientRect().top >= top) return lines;
      within = first;
    }
  };

  return {
    note: () => {
      if (hasSize(box)) place = box.scrollTop === 0 ? null : { lines: linesInSight(), scrolled: box.scrollTop };
      else if (place !== null) place.scrolled = null;
    },
    putBack: () => {
      const line = place?.lines.find(({ element }) => hasSize(element));
      if (line === undefined) return;
      const top = (place!.scrolled ?? box.scrollTop) + standsAt(line.element) - line.at;
      if (Math.abs(top - box.scrollTop) >= 1) box.scrollTop = top;
    },
  };
}

/** Holds what is being read in the box, over a page that is hidden. The box's first child has all its content, and the box is another one for each thing it shows, `showing`. */
export function useHeldPlace(box: RefObject<HTMLElement | null>, showing?: string): void {
  useLayoutEffect(() => {
    const element = box.current!;
    const content = element.firstElementChild!;
    const place = readPlace(element, content);
    const observer = new SizeObserver((_, shown) => {
      if (shown) place.putBack();
      place.note();
    });
    observer.observe(element);
    observer.observe(content);
    element.addEventListener('scroll', place.note, { passive: true });
    return () => {
      observer.disconnect();
      element.removeEventListener('scroll', place.note);
    };
  }, [showing, box]);
}
