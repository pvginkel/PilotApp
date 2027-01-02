/**
 * The overlay (F28.1): what opens as a document. Off a phone a document, an attachment, the
 * handbook, the journal and the project document are each a tab (`use-doc-tabs.ts`): in the timeline's place,
 * the side panel beside it, at the timeline's width, on the page's own colour, its head's and its
 * foot's text in the timeline's column; no maximize, backdrop or cross, closed by its tab's cross
 * or Done and never by Esc; its body's scroll kept while another tab shows, set back once its read
 * is drawn. It takes the focus as it shows where the focus would be lost under it, and gives it
 * back as it closes to what had it before where the focus is lost then. Off a phone the session
 * log is a popover over the tab showing (F69.1): in one place and of one size, 90 % of the
 * column's text width, centred on it and between the stage's top and bottom, at most 560 px high,
 * not scrolling with what lies under it; the full debrief's is of the same width and place and at
 * most 640 px high, an arrow back to the debrief at the left of its head (F26.10). Its cross, Esc
 * and a press outside it close it, and so does a click on a link to its own address, its opener's. It takes the focus as it opens, and
 * gives it back as it closes to what had it before where the focus is lost then.
 * Its body keeps its scroll while what it shows is read again, and starts at its top for each thing
 * it shows afresh; in a page that is hidden its scroll is neither set back nor kept until the page is
 * shown, and what was being read stands in its place then (read-place.ts). A segment in it goes to
 * its block in its body, which flashes (F33), and opened at a block it goes there once its body
 * draws it, in a page that is hidden as that is shown, and again at each press on the block's link;
 * either opens the block's collapsed section (F31.5), and lands on the section's heading where the
 * block has a section of its own, else on the block's top. Its head carries the link
 * icon and Discuss, quoting what it shows (F187.1, F39.1), after Pilot's job on it and its Undo
 * where it has them (F28.10), its
 * buttons level with its title's first line, and its last line, where what it shows has one, an
 * alert across its width. A document's head is three lines (F28.2), its title two lines at most and
 * on a phone level with the arrow back, its plan step and its state under the buttons and across the
 * head from the title's left edge. A strip under the head,
 * where what it shows has one, says what Pilot does on it (F28.9). On a phone it is a view pushed
 * over the tabs (F98.4): the whole screen over the head and the tabs, with no animation, no
 * backdrop, no maximize and no cross, an arrow back at the left of its head where the head's arrow
 * to the home stands; the arrow, Esc and Back take it off (`use-phone-tab.ts`), and its body keeps its
 * scroll while another view lies over it, as it scrolls and as it leaves the screen, set back as it
 * shows again once its read is drawn. There it takes the focus as it opens, and again when what it
 * shows replaces what had it, and gives it back as it closes to what had it before, as a dialog does;
 * the timeline under it takes none meanwhile (the project's route).
 */

import { useCallback, useContext, useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import { flushSync } from 'react-dom';
import { useRouter } from '@tanstack/react-router';
import { ArrowLeft } from 'lucide-react';
import { focusLost, LAYERS, onceSized, PopSheet, ScrollBar, SizeObserver, smoothly, useEscape } from 'pilot-ui';
import { readPlace } from '@/components/overlay/read-place';
import { goOnceSized, scrollToIn } from '@/components/overlay/scroll-to';
import { blockKey, FlashContext, GoToContext, useFlashes } from '@/components/timeline/flash';
import { landingOf, SectionsContext, useSections } from '@/components/timeline/sections';
import { DocTabContext } from '@/hooks/use-doc-tabs';
import { PhoneViewContext, type PhoneView } from '@/hooks/use-phone-tab';
import { useReached } from '@/hooks/use-reached';
import { giveFocus } from '@/lib/first-focus';
import { cn } from '@/lib/utils';

interface OverlayProps {
  /** What it shows, by a key of its own. */
  showing: string;
  /** A block of what it shows, to go to once its body draws it, and again at a later press (`use-reached.ts`). */
  at?: { item: string; block: string; press: number | undefined } | null;
  /** Its head's titles: the title and the line under it; in a document's head the title alone. */
  titles: ReactNode;
  /** Its head is a document's, of three lines (F28.2). */
  doc?: boolean;
  /** A document's head's lines under its title. */
  lines?: ReactNode;
  /** Off a phone, before its titles: the arrow back in its frame, the full debrief's to the debrief. */
  back?: ReactNode;
  /** Off a phone its popover is the taller frame: the full debrief's. */
  tall?: boolean;
  /** Its head's buttons, once what it shows is read: Pilot's job on it, its Undo, the link icon and Discuss. */
  acts?: ReactNode;
  /** Its head's last line, across its width: Pilot's alert on a document. */
  alert?: ReactNode;
  /** Under its head: what Pilot does on a document that is Pilot's. */
  strip?: ReactNode;
  foot: ReactNode;
  /** Closes it: `useOverlayClose`'s; off a phone, a tab's close is its tab's. */
  onClose: () => void;
  /** Its body, the scroll container, for what it shows. */
  bodyRef?: RefObject<HTMLDivElement | null>;
  /** Its body's scroll is its own, kept by no tab or view: the session log's, which sticks to its end (F69.2). */
  ownScroll?: boolean;
  children: ReactNode;
}

export function Overlay({
  showing,
  at = null,
  titles,
  doc = false,
  lines = null,
  back = null,
  tall = false,
  acts = null,
  alert = null,
  strip = null,
  foot,
  onClose,
  bodyRef,
  ownScroll = false,
  children,
}: OverlayProps) {
  const phoneView = useContext(PhoneViewContext);
  const view = phoneView !== null;
  const tab = useContext(DocTabContext);
  const inTab = tab !== null;
  // Off a phone outside a tab: the session log's popover.
  const pop = !view && !inTab;
  // Where its body's scroll is kept while another tab shows, or another view lies over it.
  const kept = ownScroll ? null : (tab ?? phoneView);
  const ownBody = useRef<HTMLDivElement>(null);
  const body = bodyRef ?? ownBody;
  const { fresh, flashed, flash } = useFlashes();
  const isOwnLink = useIsOwnLink();
  const sections = useSections(at === null ? null : blockKey(at.item, at.block));
  // Its body for what it shows is where it was left, as its body mounts.
  const [left, setLeft] = useState(() => ({ showing, top: kept?.scroll ?? 0 }));
  if (left.showing !== showing) setLeft({ showing, top: kept?.scroll ?? 0 });
  // What its body draws may come after the body mounts, its read gone from the cache: the scroll is
  // set back once, as its column first draws, unless it scrolls first. The browser holds it to
  // what the body reaches.
  useLayoutEffect(() => {
    if (left.top === 0) return;
    const element = body.current!;
    const column = element.firstElementChild!;
    const setBack = () => {
      if (!draws(column)) return false;
      element.scrollTop = left.top;
      return true;
    };
    if (setBack()) return;
    const observer = new SizeObserver(() => {
      if (setBack()) stop();
    });
    const stop = () => {
      observer.disconnect();
      element.removeEventListener('scroll', stop);
    };
    observer.observe(column);
    element.addEventListener('scroll', stop);
    return stop;
  }, [left, body]);
  // Ahead of the block it may be opened at meanwhile, which then has the last word.
  useHeldPlace(showing, body);
  // The view its body is in as it is drawn.
  const inView = useRef<PhoneView | null>(null);
  useLayoutEffect(() => {
    inView.current = ownScroll ? null : phoneView;
  });
  // A view's body is kept where it stands as it leaves the screen too, its column with it: the browser
  // tells of a scroll with its next frame, and tells nothing of a body gone by then. One at its top may
  // be waiting for its read, and keeps the place it had.
  const columnRef = useCallback(
    (column: HTMLDivElement) => () => {
      const { scrollTop } = column.parentElement!;
      if (scrollTop > 0) inView.current?.keep(scrollTop);
    },
    [],
  );
  const blockIn = (blockId: string) => body.current!.querySelector<HTMLElement>(`[data-block-id="${CSS.escape(blockId)}"]`);
  // The block is drawn in the body. It answers the scroll made.
  const goTo = (itemId: string, blockId: string, behavior: ScrollBehavior = smoothly()) => {
    const [scroller, block] = [body.current!, blockIn(blockId)!];
    const scroll = () => scrollToIn(scroller, block, behavior, landingOf(scroller, block));
    scroll();
    flash(blockKey(itemId, blockId));
    return scroll;
  };
  const goToSegment = (itemId: string, blockId: string) => {
    // Its collapsed section opens first, so that the block is drawn to go to.
    flushSync(() => sections.open(blockKey(itemId, blockId)));
    goTo(itemId, blockId);
  };
  // The block it was opened at, once gone to.
  const reached = useReached();
  useLayoutEffect(() => {
    if (at === null) return undefined;
    const key = blockKey(at.item, at.block);
    if (reached.has(key, at.press) || blockIn(at.block) === null) return undefined;
    return goOnceSized(body.current!, () => {
      reached.set(key, at.press);
      return goTo(at.item, at.block, 'instant');
    });
  });

  const held = (
    <>
      {strip}
      <div key={showing} className="scroll-frame">
        <div
          ref={body}
          className="sheet-body scroll-view"
          onScroll={kept === null ? undefined : ({ currentTarget: element }) => void onceSized(element, () => kept.keep(element.scrollTop))}
          data-testid="overlay.body"
        >
          <div ref={columnRef} className="column">
            {children}
          </div>
        </div>
        <ScrollBar view={body} testId="overlay.scrollbar" />
      </div>
      {foot && (
        <div className="sheet-foot" data-testid="overlay.foot">
          {foot}
        </div>
      )}
    </>
  );

  return (
    <FlashContext.Provider value={{ fresh, flashed }}>
      <GoToContext.Provider value={goToSegment}>
        <SectionsContext.Provider value={sections}>
          {pop ? (
            <PopSheet
              className={cn('sheet', 'pop', tall && 'tall')}
              headClassName="sheet-head"
              back={back}
              titles={titles}
              acts={acts}
              last={alert}
              onClose={onClose}
              opener={isOwnLink}
              showing={showing}
              testId="overlay"
            >
              {held}
            </PopSheet>
          ) : (
            <Sheet view={view} showing={showing} back={back} titles={titles} doc={doc} lines={lines} acts={acts} alert={alert} onClose={onClose}>
              {held}
            </Sheet>
          )}
        </SectionsContext.Provider>
      </GoToContext.Provider>
    </FlashContext.Provider>
  );
}

/** Holds what is being read in the body, which is another for each thing it shows, over a page that is hidden. */
function useHeldPlace(showing: string, body: RefObject<HTMLDivElement | null>) {
  useLayoutEffect(() => {
    const element = body.current!;
    const column = element.firstElementChild!;
    const place = readPlace(element, column);
    const observer = new SizeObserver((_, shown) => {
      if (shown) place.putBack();
      place.note();
    });
    observer.observe(element);
    observer.observe(column);
    element.addEventListener('scroll', place.note, { passive: true });
    return () => {
      observer.disconnect();
      element.removeEventListener('scroll', place.note);
    };
  }, [showing, body]);
}

interface SheetProps extends Pick<OverlayProps, 'showing' | 'back' | 'titles' | 'doc' | 'lines' | 'acts' | 'alert' | 'onClose' | 'children'> {
  /** A phone's view, else a tab. */
  view: boolean;
}

/** A tab, or a phone's view. */
function Sheet({ view, showing, back, titles, doc, lines, acts, alert, onClose, children }: SheetProps) {
  const sheet = useRef<HTMLElement>(null);
  const titlesId = useId();
  const [opener] = useState(() => document.activeElement);
  useEffect(() => {
    const drawn = sheet.current!;
    giveFocus(() => {
      if (drawn.contains(document.activeElement) || (!view && !focusLost())) return;
      drawn.focus({ preventScroll: true });
    });
  }, [showing, view]);
  useEffect(
    () => () => {
      if (!(opener instanceof HTMLElement) || !opener.isConnected) return;
      if (!view && (!focusLost() || opener.closest('[inert]') !== null)) return;
      opener.focus();
    },
    [opener, view],
  );
  useEscape(LAYERS.sheet, view, onClose);

  return (
    <section
      ref={sheet}
      className={cn('sheet', !view && 'tabbed')}
      role={view ? 'dialog' : 'tabpanel'}
      aria-labelledby={titlesId}
      tabIndex={-1}
      data-testid="overlay"
    >
      <div className={cn('sheet-head', doc && 'doc-head')} data-testid="overlay.head">
        {view ? (
          <button
            type="button"
            className="btn btn-ghost btn-icon view-back"
            onClick={onClose}
            title="Back"
            aria-label="Back"
            data-testid="overlay.back"
          >
            <ArrowLeft className="icon" aria-hidden="true" />
          </button>
        ) : (
          back
        )}
        <div id={titlesId} className="titles">
          {titles}
        </div>
        {acts}
        {lines}
        {alert}
      </div>
      {children}
    </section>
  );
}

/** Whether an element is in a link to the address showing, the popover's: its opener. */
function useIsOwnLink(): (target: Element) => boolean {
  const { history } = useRouter();
  return useCallback(
    (target) => {
      const link = target.closest('a[href]');
      if (!(link instanceof HTMLAnchorElement) || link.origin !== window.location.origin) return false;
      return link.pathname === new URL(history.location.pathname, window.location.origin).pathname;
    },
    [history],
  );
}

/** The column holds something drawn: its height is more than its padding's, and it has none without a size. */
function draws(column: Element): boolean {
  const style = getComputedStyle(column);
  return column.clientHeight > parseFloat(style.paddingTop) + parseFloat(style.paddingBottom);
}

/** What it shows where a read of it fails (F113). */
export function DidNotLoad({ what = 'The document' }: { what?: string }) {
  return (
    <p className="item-sub" data-testid="overlay.failed">
      {what} did not load.
    </p>
  );
}
