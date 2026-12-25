/**
 * Where the reader stands (F165.2, F165.3; the mockup's `reader.js`, `convTo`, `railTo` and `callAtTop`):
 * its conversation and its rail, two boxes that scroll by themselves. It opens at the call selected, its
 * bar at the conversation's top under the day and the wait before it, its line in the middle of the rail;
 * a call selected after that is scrolled to in the same way, its line brought just into sight. A tab that
 * comes back to a conversation finds it where it was read (`use-kept-scroll.ts`), and with no call the
 * conversation stands where its box puts it. As the person scrolls it, the rail keeps the line of the call
 * at its top in sight; the reader's own scrolls move the rail to the call they are to, and no further.
 *
 * Whatever comes above the place read, the texts of the calls before it, leaves it where it is: the call the
 * reader went to at the top, until the person scrolls, then whatever begins first of what they see, a call
 * or a block of one. The reader holds it itself as the conversation's size changes, the browser's own
 * anchoring being off (reader.css), which would do so a second time.
 *
 * The boxes hold an element a call, each naming its call in `data-call`, the conversation's with its blocks
 * in a `.rd-body` that they are placed in, `absent` while they have not come.
 */

import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react';
import type { KeptBox } from '@/hooks/use-kept-scroll';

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

/** Where what stands at the place read begins: a call with the day and the wait before it, or a block in one. */
const topOf = (element: HTMLElement): number => (element.dataset.call === undefined ? (element.offsetParent as HTMLElement).offsetTop + element.offsetTop : startOf(element));

/** What begins first of all that is seen in the conversation `box`: a call, or a block of the one at its top; where that fills the box, the block that does. Not what stands for texts that have not come, which leaves with their coming. None while it holds no call. */
function placeRead(box: HTMLElement): HTMLElement | null {
  const call = callAtTop(box);
  if (call === null) return null;
  const section = elementOf(box, call)!;
  if (startOf(section) >= box.scrollTop - CLEAR) return section;
  const blocks = [...section.querySelectorAll<HTMLElement>('.rd-body:not(.absent) > *')];
  const [above, below] = [box.scrollTop, box.scrollTop + box.clientHeight];
  const begins = blocks.find((block) => topOf(block) >= above);
  if (begins !== undefined && topOf(begins) < below) return begins;
  let next = section.nextElementSibling;
  while (next instanceof HTMLElement && next.dataset.call === undefined) next = next.nextElementSibling;
  if (next instanceof HTMLElement && begins === undefined && startOf(next) < below) return next;
  return blocks.filter((block) => topOf(block) < above).at(-1) ?? section;
}

/** The conversation `box` scrolled to `top`; answers where it then stands, which its end may keep it from. */
function scrolled(box: HTMLElement, top: number): number {
  box.scrollTop = top;
  return box.scrollTop;
}

interface ReaderBoxes {
  conversation: RefObject<HTMLElement | null>;
  rail: RefObject<HTMLElement | null>;
}

/** The scrolls of the reader's boxes with `call` selected, `drawn` once they hold the calls; `kept`, the conversation's box, whose scroll the tab keeps. */
export function useReaderScroll({ conversation, rail }: ReaderBoxes, call: number | null, drawn: boolean, { comesBack: comes, returning }: KeptBox): void {
  const [comesBack] = useState(comes);
  // The call last scrolled to, none before the reader opened; and where the conversation then stood.
  const at = useRef<{ call: number | null } | null>(null);
  const own = useRef<number | null>(null);
  // The place read: what begins there, where it began in the conversation as it was last seen, and how far under its top; none until there is one.
  const place = useRef<{ element: HTMLElement; top: number; under: number } | null>(null);
  // Mounted anew, as React does twice in development, its boxes are set back anew too: it opens again.
  useLayoutEffect(
    () => () => {
      at.current = null;
    },
    [],
  );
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
    const top = startOf(section);
    own.current = scrolled(box, top);
    place.current = { element: section, top, under: 0 };
  }, [conversation, rail, call, drawn, comesBack]);

  useEffect(() => {
    const box = conversation.current;
    if (box === null) return;
    const hold = () => {
      const read = place.current;
      if (read === null || returning() || !read.element.isConnected) return;
      read.top = topOf(read.element);
      own.current = scrolled(box, read.top - read.under);
    };
    const growing = new ResizeObserver(hold);
    for (const child of box.children) growing.observe(child);
    let frame = 0;
    const follow = () => {
      frame = 0;
      const top = callAtTop(box);
      if (top !== null && rail.current !== null) railTo(rail.current, top, false);
    };
    const onScroll = () => {
      if (box.scrollTop === own.current) return;
      own.current = null;
      // What came above the place since the frame before has moved it already, which the box's growth tells after the scroll.
      const read = place.current;
      const moved = read !== null && read.element.isConnected ? topOf(read.element) - read.top : 0;
      if (moved !== 0) own.current = scrolled(box, box.scrollTop + moved);
      const element = returning() ? null : placeRead(box);
      const top = element === null ? 0 : topOf(element);
      place.current = element === null ? null : { element, top, under: top - box.scrollTop };
      if (frame === 0) frame = requestAnimationFrame(follow);
    };
    box.addEventListener('scroll', onScroll, { passive: true });
    return () => {
      growing.disconnect();
      box.removeEventListener('scroll', onScroll);
      cancelAnimationFrame(frame);
    };
  }, [conversation, rail, returning]);
}
