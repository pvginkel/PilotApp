/**
 * Where the reader stands (F165.2, F165.3; the mockup's `reader.js`, `convTo`, `railTo` and `callAtTop`):
 * its conversation and its rail, two boxes that scroll by themselves. It opens at the call selected, its bar
 * at the conversation's top under the day and the wait before it, its line in the middle of the rail; a call
 * selected after that is scrolled to in the same way, at every press on it (`use-call-selection.ts`), its
 * line brought just into sight, or to the middle where the chart selected it. One selected by its bar leaves
 * the conversation where it is, the call standing where the person has it. A tab that comes back to a
 * conversation finds it where it was read (`use-kept-scroll.ts`), and with no call the conversation stands
 * where its box puts it. As the person scrolls it, the rail keeps the line of the call at its top in sight;
 * the reader's own scrolls move the rail to the call they are to, and no further.
 *
 * Whatever comes above the place read, the texts of the calls before it, leaves it where it is: the call the
 * reader went to at the top, until the person scrolls, then whatever begins first of what they see, a call
 * or a block of one. What the person presses in sight is the place read then, so that what opens there does
 * so under it, and what they fold from below its head comes back into sight; a call pressed by its bar,
 * where it begins in sight. Where the browser's search goes to a hit out of sight, which opens
 * (`reader-fold.tsx`), the place is where it goes. The reader holds it itself as the conversation's size
 * changes, the browser's own anchoring being off (reader.css), which would do so a second time.
 *
 * In a page that is hidden neither box has a size, and what is to be scrolled waits until the page is shown:
 * the call selected meanwhile, the line the rail is to follow to, and a scroll whose event comes only after
 * the hiding, which is read then. The conversation's size tells, since a narrow drawer has no rail, which
 * owes it nothing.
 *
 * The boxes hold an element a call, each naming its call in `data-call`, the conversation's with its blocks
 * in a `.rd-body` that they are placed in, `absent` while they have not come, a text at its fold in a
 * `.rd-clip`.
 */

import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react';
import { hasSize, onceSized, SizeObserver } from 'pilot-ui';
import type { CallSelection } from '@/hooks/use-call-selection';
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

/** The height of the bar over `block`, which covers what stands at the conversation's top. */
const barOf = (block: HTMLElement): number => block.closest('[data-call]')!.querySelector<HTMLElement>('.rd-bar')!.offsetHeight;

/** The conversation `box` scrolled to `top`; answers where it then stands, which its end may keep it from. */
function scrolled(box: HTMLElement, top: number): number {
  box.scrollTop = top;
  return box.scrollTop;
}

/** The place read in the conversation, and the reader's own scrolls of it, which leave that where it is. */
class HeldPlace {
  /** What begins there, where it began in the conversation as it was last seen, and how far under its top; none until there is one. */
  private read: { element: HTMLElement; top: number; under: number } | null = null;
  /** Where the reader's own scroll left the conversation; none once the person has scrolled it since. */
  private own: number | null = null;
  /** The browser's search opened something: the place is where it leaves the conversation. */
  private sought = false;

  /** The conversation `box` scrolled to the call of `section`, which is the place then. */
  goTo(box: HTMLElement, section: HTMLElement): void {
    const top = startOf(section);
    this.own = scrolled(box, top);
    this.read = { element: section, top, under: 0 };
  }

  /** What `box` holds changed its size: what begins at the place is brought back to where it stood. */
  hold(box: HTMLElement, returning: KeptBox['returning']): void {
    if (this.sought) {
      this.take(box, returning);
      return;
    }
    const { read } = this;
    if (read === null || returning() || !read.element.isConnected) return;
    read.top = topOf(read.element);
    this.own = scrolled(box, read.top - read.under);
  }

  /** `box` was scrolled: the place is taken anew, unless the scroll is the reader's own; answers whether it was. */
  followScroll(box: HTMLElement, returning: KeptBox['returning']): boolean {
    if (box.scrollTop === this.own) return false;
    this.own = null;
    // What came above the place since the frame before has moved it already, which the box's growth tells after the scroll.
    const { read } = this;
    const moved = read !== null && read.element.isConnected ? topOf(read.element) - read.top : 0;
    if (moved !== 0) this.own = scrolled(box, box.scrollTop + moved);
    this.take(box, returning);
    return true;
  }

  /** The person pressed `target` in `box`: the call whose bar it is on, or else the block it is in, is the place, where that is in sight. */
  press(box: HTMLElement, target: Element): void {
    const call = target.closest('.rd-bar')?.closest<HTMLElement>('[data-call]');
    const block = call ?? target.closest<HTMLElement>('.rd-block, .rd-body > *');
    if (block === null) return;
    const top = topOf(block);
    // A call that begins above is read by one of its blocks, which is the place already.
    if (block === call && top < box.scrollTop) return;
    if (top + block.offsetHeight <= box.scrollTop || top >= box.scrollTop + box.clientHeight) return;
    const folds = target.closest('[aria-expanded="true"]') !== null;
    this.read = { element: block, top, under: folds ? Math.max(top - box.scrollTop, barOf(block)) : top - box.scrollTop };
  }

  /** The browser's search opened something in the conversation. */
  seek(): void {
    this.sought = true;
    this.read = null;
  }

  /** What begins at the place read, once it is to be taken anew. */
  private take(box: HTMLElement, returning: KeptBox['returning']): void {
    this.sought = false;
    const element = returning() ? null : placeRead(box);
    const top = element === null ? 0 : topOf(element);
    this.read = element === null ? null : { element, top, under: top - box.scrollTop };
  }
}

/** Opens a text of `box` scrolled inside its fold, `target`, to a hit or a link in the lines cut off there, what was gone to standing where the browser had it. */
function openClipped(box: HTMLElement, target: EventTarget | null): void {
  if (!(target instanceof HTMLElement) || !target.matches('.rd-clip') || target.scrollTop === 0) return;
  const past = target.scrollTop;
  target.dispatchEvent(new Event('beforematch', { bubbles: true }));
  box.scrollTop += past;
}

interface ReaderBoxes {
  conversation: RefObject<HTMLElement | null>;
  rail: RefObject<HTMLElement | null>;
}

/** Scrolls the reader's boxes to the call of `selection`, `drawn` once they hold the calls, but the conversation where it `comesBack` to where it was read. */
function useSelectionScroll({ conversation, rail }: ReaderBoxes, place: HeldPlace, selection: CallSelection | null, drawn: boolean, comesBack: boolean): void {
  // The selection last scrolled to, none before the reader opened.
  const at = useRef<{ selection: CallSelection | null } | null>(null);
  // Mounted anew, as React does twice in development, its boxes are set back anew too: it opens again.
  useLayoutEffect(
    () => () => {
      at.current = null;
    },
    [],
  );
  useLayoutEffect(() => {
    const [box, lines] = [conversation.current, rail.current];
    if (!drawn || box === null || lines === null || at.current?.selection === selection) return undefined;
    return onceSized(box, () => {
      const opens = at.current === null;
      at.current = { selection };
      if (selection === null) return;
      const { call, from } = selection;
      railTo(lines, call, opens || from === 'chart');
      const section = elementOf(box, call);
      if (section === null || (opens ? comesBack : from === 'bar')) return;
      place.goTo(box, section);
    });
  }, [conversation, rail, place, selection, drawn, comesBack]);
}

/** Holds the place read as the conversation's size changes, takes it anew as the person scrolls and presses there, and has the rail follow. */
function usePlaceHeld({ conversation, rail }: ReaderBoxes, place: HeldPlace, returning: KeptBox['returning']): void {
  useEffect(() => {
    const box = conversation.current;
    if (box === null) return;
    // It was scrolled, and had no size as the event came.
    let unread = false;
    const growing = new SizeObserver(() => {
      // Ahead of the place, which it takes anew.
      if (unread) onScroll();
      place.hold(box, returning);
    });
    for (const child of box.children) growing.observe(child, { judgedBy: box });
    let frame = 0;
    let letGo = () => {};
    const follow = () => {
      frame = 0;
      letGo = onceSized(box, () => {
        const top = callAtTop(box);
        if (top !== null && rail.current !== null) railTo(rail.current, top, false);
      });
    };
    const onScroll = () => {
      unread = !hasSize(box);
      if (!unread && place.followScroll(box, returning) && frame === 0) frame = requestAnimationFrame(follow);
    };
    const onPress = ({ target }: MouseEvent) => {
      if (target instanceof Element && !returning()) place.press(box, target);
    };
    const onFound = () => place.seek();
    const onClipped = ({ target }: Event) => openClipped(box, target);
    box.addEventListener('scroll', onScroll, { passive: true });
    box.addEventListener('scroll', onClipped, { capture: true, passive: true });
    box.addEventListener('click', onPress, { capture: true });
    box.addEventListener('beforematch', onFound);
    return () => {
      growing.disconnect();
      box.removeEventListener('scroll', onScroll);
      box.removeEventListener('scroll', onClipped, { capture: true });
      box.removeEventListener('click', onPress, { capture: true });
      box.removeEventListener('beforematch', onFound);
      cancelAnimationFrame(frame);
      letGo();
    };
  }, [conversation, rail, place, returning]);
}

/** The scrolls of the reader's boxes at `selection`, `drawn` once they hold the calls; `kept`, the conversation's box, whose scroll the tab keeps. */
export function useReaderScroll(boxes: ReaderBoxes, selection: CallSelection | null, drawn: boolean, { comesBack: comes, returning }: KeptBox): void {
  const [comesBack] = useState(comes);
  const [place] = useState(() => new HeldPlace());
  useSelectionScroll(boxes, place, selection, drawn, comesBack);
  usePlaceHeld(boxes, place, returning);
}
