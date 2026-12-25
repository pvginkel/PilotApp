/**
 * Where the reader stands (F165.2, F165.3; the mockup's `reader.js`, `convTo`, `railTo` and `callAtTop`):
 * its conversation and its rail, two boxes that scroll by themselves. It opens at the call selected, its
 * bar at the conversation's top under the day and the wait before it, its line in the middle of the rail;
 * a call selected after that is scrolled to in the same way, its line brought just into sight. A tab that
 * comes back to a conversation finds it where it was read (`use-kept-scroll.ts`), and with no call the
 * conversation stands where its box puts it. As the person scrolls it, the rail keeps the line of the call
 * at its top in sight; the reader's own scrolls move the rail to the call they are to, and no further.
 *
 * The boxes hold an element a call, each naming its call in `data-call`.
 */

import { useEffect, useLayoutEffect, useRef, type RefObject } from 'react';

/** What a line of the rail stands clear of the rail's foot by, and under the head of its day. */
const CLEAR = 4;
const HEAD = 28;

/** Where a call's section starts, the day and the wait before it with it. */
function startOf(section: HTMLElement): number {
  const before = section.previousElementSibling;
  return before instanceof HTMLElement && before.dataset.call === undefined ? before.offsetTop : section.offsetTop;
}

const elementOf = (box: HTMLElement, call: number) => box.querySelector<HTMLElement>(`[data-call="${call}"]`);

/** The rail scrolled to the line of `call`: into its middle, or just into sight. */
function railTo(rail: HTMLElement, call: number, middle: boolean): void {
  const line = elementOf(rail, call);
  if (line === null) return;
  const { offsetTop: top, offsetHeight: height } = line;
  if (middle) rail.scrollTop = top - (rail.clientHeight - height) / 2;
  else if (top < rail.scrollTop + HEAD) rail.scrollTop = top - HEAD;
  else if (top + height > rail.scrollTop + rail.clientHeight - CLEAR) rail.scrollTop = top + height + CLEAR - rail.clientHeight;
}

/** The call at the top of the conversation `box`; none while it holds none. */
export function callAtTop(box: HTMLElement): number | null {
  const sections = box.querySelectorAll<HTMLElement>('[data-call]');
  let low = 0;
  let high = sections.length - 1;
  while (low < high) {
    const middle = (low + high + 1) >> 1;
    if (startOf(sections[middle]) <= box.scrollTop + CLEAR) low = middle;
    else high = middle - 1;
  }
  return sections.length === 0 ? null : Number(sections[low].dataset.call);
}

interface ReaderBoxes {
  conversation: RefObject<HTMLElement | null>;
  rail: RefObject<HTMLElement | null>;
}

/** The scrolls of the reader's boxes with `call` selected, `drawn` once they hold the calls; `comesBack`, where the tab finds the conversation where it was read. */
export function useReaderScroll({ conversation, rail }: ReaderBoxes, call: number | null, drawn: boolean, comesBack: boolean): void {
  // The call last scrolled to, none before the reader opened; and where the conversation then stood.
  const at = useRef<{ call: number | null } | null>(null);
  const own = useRef<number | null>(null);
  useLayoutEffect(() => {
    const [box, lines] = [conversation.current, rail.current];
    if (!drawn || box === null || lines === null) return;
    const opens = at.current === null;
    if (at.current?.call === call) return;
    at.current = { call };
    if (call === null) return;
    railTo(lines, call, opens);
    const section = elementOf(box, call);
    if (section === null || (opens && comesBack)) return;
    box.scrollTop = startOf(section);
    own.current = box.scrollTop;
  }, [conversation, rail, call, drawn, comesBack]);

  useEffect(() => {
    const box = conversation.current;
    if (box === null) return;
    let frame = 0;
    const follow = () => {
      frame = 0;
      const top = callAtTop(box);
      if (top !== null && rail.current !== null) railTo(rail.current, top, false);
    };
    const onScroll = () => {
      if (box.scrollTop === own.current || frame !== 0) return;
      own.current = null;
      frame = requestAnimationFrame(follow);
    };
    box.addEventListener('scroll', onScroll, { passive: true });
    return () => {
      box.removeEventListener('scroll', onScroll);
      cancelAnimationFrame(frame);
    };
  }, [conversation, rail]);
}
