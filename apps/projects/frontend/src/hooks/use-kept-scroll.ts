/**
 * Where a box of a view tab is scrolled to, kept with the tab in the browser (F161.1, F160.10), each box
 * its own (`KeptScroll`): the ref of the box, which sets it back to where the tab was left, down and
 * sideways, as its view is drawn, the view growing to it, until the person scrolls it: until it stands
 * there and the box is no longer being filled, which it says as `aria-busy`. Content that grows shorter
 * meanwhile, as in a drawer that takes its width, moves the box to its end, which is no scroll of theirs.
 * Nor is one of the browser's own anchoring, which would move the box after a line that comes over what
 * stands in it: that is off while the box is being set back, `data-returning` (`dashboard.css`), and on
 * again from there, and from the person's own scroll. Where it is scrolled to is kept a moment after a
 * scroll, and as the box or the tab leaves the screen.
 *
 * In a page that is hidden the box has no size, and can neither be set back nor read. So it is set back once
 * the page is shown, its top too where it is to start there, and a scroll whose event comes only after the
 * hiding is read then.
 *
 * A box shows one thing after another, the drawer its lists and its conversations, the main area and the
 * table the view in one place after another, and says which, `shows`: where the tab was left is that of
 * what it shows as the tab comes to hand, anything else starts at its top, and what it showed before
 * while the tab is at hand stands where it was left.
 *
 * What a person opened in a box is the page's, and so is its height: the browser keeps where the box would
 * stand with all of it folded, as a reload finds it, and the page where it stands. An element that is open is
 * a `.stands-open` and names the height it folds to, `data-folds-to`.
 */

import { useCallback, useRef, useState, type RefCallback } from 'react';
import { cssPx, hasSize, SizeObserver } from 'pilot-ui';
import { keepScroll, scrollOf, type ScrollBox } from '@/hooks/use-view-tabs';
import { UNSCROLLED, type Spot } from '@/lib/browser-state';

const TOP: Spot = UNSCROLLED.table;

const same = (one: Spot, other: Spot) => one.top === other.top && one.left === other.left;

/** Whether a box at `now` stands where it was `set`, or at the end of its content, `most`, that has grown shorter than that. */
const heldAt = (now: number, set: number, most: number) => Math.abs(now - Math.min(set, most)) <= 1;

/** Where a box stands, and where the browser keeps it, with nothing in it open. */
interface Stood {
  at: Spot;
  kept: Spot;
}

const AT_TOP: Stood = { at: TOP, kept: TOP };

/** Where each box was left, by its tab and its name, while the page lasts. */
const stood = new Map<string, Stood>();

const keyOf = (id: string, box: ScrollBox) => `${id} ${box}`;

/** Where the box `box` of the tab `id` was left: by this page, unless the browser has kept it elsewhere since. */
function leftAt(id: string, box: ScrollBox): Stood {
  const kept = scrollOf(id, box);
  const left = stood.get(keyOf(id, box));
  return left !== undefined && same(left.kept, kept) ? left : { at: kept, kept };
}

/** How much of what is `open` in `box`, scrolled out of it above, folds away: each element's height past the one it folds to, but one's inside another. */
function foldsAway(box: HTMLElement, open: HTMLCollectionOf<HTMLElement>): number {
  let height = 0;
  for (const element of open) {
    if (element.parentElement!.closest('.stands-open') !== null) continue;
    const folded = Number(element.dataset.foldsTo);
    const past = cssPx(box.getBoundingClientRect().top - element.getBoundingClientRect().top) - folded;
    height += Math.max(Math.min(past, element.offsetHeight - folded), 0);
  }
  return height;
}

/** A box whose scroll is kept. */
export interface KeptBox {
  /** The ref of the box. */
  scrollRef: RefCallback<HTMLElement>;
  /** The tab comes to hand on what the box shows, which is set back to where it was scrolled to. */
  comesBack: boolean;
  /** Whether it is being set back still, so that nothing else is to hold it where it stands. */
  returning: () => boolean;
}

/** `shows` null while the box is closed, and undefined until the page can tell. */
export function useKeptScroll(id: string, box: ScrollBox, shows: string | null | undefined): KeptBox {
  // What it showed as the tab came to hand, and where each thing shown since was left.
  const [first, setFirst] = useState(shows);
  if (first === undefined && shows !== undefined) setFirst(shows);
  const [left] = useState(() => new Map<string | null | undefined, Stood>());
  const owed = useRef(false);
  const scrollRef = useCallback(
    (element: HTMLElement) => {
      const at = (): Spot => ({ top: element.scrollTop, left: element.scrollLeft });
      let last = left.get(shows) ?? (shows === first ? leftAt(id, box) : AT_TOP);
      const to = last.at;
      const owe = (still: boolean) => {
        owed.current = still;
        element.toggleAttribute('data-returning', still);
      };
      const [sized, far] = [hasSize(element), to.top > 0 || to.left > 0];
      owe(far || !sized);
      // Where it was set to last; none until it had a size.
      let set: Spot | null = null;
      // Found again only as the box's content changes, so that a scroll costs what is open alone.
      const open = element.getElementsByClassName('stands-open') as HTMLCollectionOf<HTMLElement>;
      const keep = () => {
        stood.set(keyOf(id, box), last);
        keepScroll(id, box, last.kept);
      };
      const restore = () => {
        element.scrollTop = to.top;
        element.scrollLeft = to.left;
        set = at();
        owe(far && (element.ariaBusy === 'true' || !same(set, to)));
      };
      if (sized) restore();
      // It was scrolled, and had no size as the event came.
      let unread = false;
      const growing = new SizeObserver(() => {
        if (unread) onScroll();
        if (owed.current) restore();
      });
      for (const child of element.children) growing.observe(child, { judgedBy: element });
      let timer: ReturnType<typeof setTimeout> | undefined;
      const onScroll = () => {
        unread = !hasSize(element);
        if (unread) return;
        const now = at();
        if (owed.current && (set === null || (heldAt(now.top, set.top, element.scrollHeight - element.clientHeight) && heldAt(now.left, set.left, element.scrollWidth - element.clientWidth)))) return;
        owe(false);
        last = { at: now, kept: { top: now.top - foldsAway(element, open), left: now.left } };
        clearTimeout(timer);
        timer = setTimeout(keep, 200);
      };
      element.addEventListener('scroll', onScroll, { passive: true });
      return () => {
        owe(false);
        growing.disconnect();
        element.removeEventListener('scroll', onScroll);
        clearTimeout(timer);
        keep();
        left.set(shows, last);
      };
    },
    [id, box, shows, first, left],
  );
  const [returning] = useState(() => () => owed.current);
  return { scrollRef, comesBack: shows != null && shows === first && !left.has(shows) && leftAt(id, box).at.top > 0, returning };
}
