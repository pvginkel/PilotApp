/**
 * A project's timeline (F8): its prose and work items in their order under their date and step
 * dividers (F9, F9.1), the opening first; one shorter than the page stands at its top. It opens at
 * its end, a project's own on each project (F1.6), and at its end it follows what arrives unless
 * the reader has scrolled away from it, or opened something that took the end out of reach: the
 * reader's own open or close never moves the top of what they read (use-own-growth.ts). A new item
 * flashes (F8.2).
 *
 * The first open urgent item that is not Pilot's has a banner pinned to the top, whose Show goes to
 * the item and flashes it, with "+<n>" for the other such items; a finished project's has none
 * (F10.2). While items that can be acted on (use-timeline.ts `isActionable`) are scrolled out
 * above, a chip under the banner counts them and scrolls to the nearest, muted while the project's
 * badge is a ring (F11, F1.4). A finished project's timeline ends in
 * "Finished · <stamp>", every item but the opening done by Finish (F5.3), and under it the archive
 * question its latest finish put, open or as its done line (F5.6). Each conversation with Pilot
 * stands among the rows where it opened, never moving, and one opened after a finish under the
 * archive question (rows.ts, conversation.tsx, F150.24). A new project paused by its
 * Create has, once its setup is done, the ready box at its foot, gone at the resume (F48.3,
 * project-ready.tsx).
 *
 * Pilot's jobs show on the items they follow from, not as lines of their own, the setup's aside
 * (F59.1, job.tsx).
 *
 * Opened at an item's address, the timeline goes to the item and flashes it; at a block's, to the
 * block, its collapsed section opened (F31.5), or to its item where its line or its card stands for
 * it; an address it draws nothing for leaves it at its end, a toast saying the item is not on the
 * timeline (F97, F185.6). An address whose item the timeline as read lacks — read before the item
 * came, as a chat's quote chip can open it — waits: the timeline is read again, and the address
 * goes to its item once that read draws it, or leaves the timeline where it stands, and says so,
 * once that read has landed without it. A press on a link to it goes there again each time
 * (`use-reached.ts`). A segment opens its block's
 * collapsed section too (F33). Under a tab or the overlay it takes no focus, and keeps its scroll.
 * Every jump lands where reading starts: an item's top at the top of the view, under the banner,
 * whatever its height; a block's own section's heading where it has one, else the block's top; the
 * flash on the block or the item, a jump's, which an arrival's is not (F185.7).
 *
 * In a page that is hidden it has no size: it stands as it was, and as the page is shown it goes to its
 * end where it follows that, else to where what was being read stands by then (read-place.ts), and counts
 * what is open above it. A scroll whose event comes only after the hiding is read then. After all that it
 * goes to the address it was opened at meanwhile.
 *
 * The timeline reads and writes, and its feed draws what was read and takes the writes as its own
 * calls.
 */

import { memo, useCallback, useLayoutEffect, useMemo, useRef, useState, type RefObject } from 'react';
import { flushSync } from 'react-dom';
import { ArrowDown, ArrowUp, Flag, TriangleAlert } from 'lucide-react';
import { cssPx, hasSize, pageZoom, ScrollBar, SizeObserver, smoothly, Time } from 'pilot-ui';
import { readPlace } from '@/components/overlay/read-place';
import { goOnceSized } from '@/components/overlay/scroll-to';
import { LinkedText } from '@/components/shared/linked-text';
import { ConversationItem } from '@/components/timeline/conversation';
import { blockKey, FlashContext, GoToContext } from '@/components/timeline/flash';
import { FoldsContext, useTimelineFolds } from '@/components/timeline/fold';
import { Item } from '@/components/timeline/item';
import { Opening } from '@/components/timeline/opening';
import { ProjectReady } from '@/components/timeline/project-ready';
import { placedOf, rowsOf, urgentIn, type Placed, type Row } from '@/components/timeline/rows';
import { landingOf, SectionsContext, useSections } from '@/components/timeline/sections';
import { GONE, useSayGone } from '@/hooks/use-landing';
import { useOwnGrowth } from '@/hooks/use-own-growth';
import { useBadgeRing } from '@/hooks/use-projects';
import { useReached } from '@/hooks/use-reached';
import { isLine, titleOf, useTimeline, type TimelineItem } from '@/hooks/use-timeline';
import { useTimelineWrites, type TimelineWrites } from '@/hooks/use-timeline-writes';
import { cn } from '@/lib/utils';

/** How far from the end, in pixels, still reads as at the end. */
const END_SLACK = 48;
/** How far under the banner an item's end may stand, in pixels, and still read as scrolled out above. */
const ABOVE_SLACK = 8;

/** Where the timeline is opened: an item, or one of its blocks, and its entry's press. */
interface Address {
  item: string;
  block: string | null;
  press: number | undefined;
}

/** A read of the timeline an address asked for, by the address's key. */
interface Ask {
  key: string;
}

/** Scrolls the timeline to a thing it draws, or to `start` in its place. */
type ScrollTo = (goal: HTMLElement, behavior?: ScrollBehavior, start?: HTMLElement) => void;

type TimelineData = NonNullable<ReturnType<typeof useTimeline>['data']>;

interface TimelineProps {
  projectId: string;
  address: Address | null;
  /** It lies under a tab or the overlay. */
  inert: boolean;
}

export function Timeline({ projectId, address, inert }: TimelineProps) {
  const { data, refetch, isFetching } = useTimeline(projectId);
  const muted = useBadgeRing(projectId);
  const writes = useTimelineWrites(projectId);
  // Over a read under way, which may predate what is asked for.
  const readAgain = useCallback(() => refetch({ cancelRefetch: true }), [refetch]);
  return <Feed data={data} reading={isFetching} readAgain={readAgain} muted={muted} writes={writes} address={address} inert={inert} />;
}

export interface FeedProps extends Omit<TimelineProps, 'projectId'> {
  /** The timeline as read; none until it is. */
  data: TimelineData | undefined;
  /** A read of it is under way. */
  reading: boolean;
  /** Reads it again, answering once that read has landed. */
  readAgain: () => Promise<unknown>;
  /** The project's badge is a ring: "N open above" is muted. */
  muted: boolean;
  writes: TimelineWrites;
}

/** The item or conversation `id` as the timeline `feed` draws it, none where it draws none. */
const articleOf = (feed: HTMLElement, id: string) => feed.querySelector<HTMLElement>(`.feed-inner > [data-item-id="${CSS.escape(id)}"]`);

/** The timeline as it is drawn: drawn anew when what it was given has changed, and not as one of its writes goes its way. */
export const Feed = memo(function Feed({ data, reading, readAgain, muted, writes, address, inert }: FeedProps) {
  const items = useMemo(() => data?.items.filter(isLine), [data]);
  const placed = useMemo(() => data && placedOf(data.items, data.conversations, data.archive_question), [data]);
  const drawn = useMemo(() => data && [...data.items.filter(isLine), ...data.conversations].map((each) => each.id), [data]);
  const finishedAt = data?.finished_at ?? null;
  const ready = (data?.ready_after ?? null) !== null;
  const question = items?.find((item) => item.id === data?.archive_question);
  const urgent = urgentIn(items ?? [], finishedAt);
  const { fresh, flashing, flashed, flash } = useFresh(drawn);
  const folds = useTimelineFolds(writes.fold, writes.unfold);
  const sections = useSections(address === null || address.block === null ? null : blockKey(address.item, address.block));
  const { feed, inner, pins, above, onScroll, scrollTo } = useFollowedEnd(data);
  const { show, goTo, goToBlock } = useJumps(feed, scrollTo, flash, sections.open);

  // On every render, after the pin to the end and after the observer: as a page that was hidden is
  // shown, the observer made first is told first, and pins to the end ahead of what goes to an address.
  useGoToAddress(feed, address, data, readAgain, reading, goTo);

  return (
    <div className="scroll-frame feed-frame">
      <div ref={feed} className="feed scroll-view" onScroll={onScroll} inert={inert} data-testid="timeline">
        <div ref={pins} className="pins">
          {urgent.length > 0 && (
            <div className="pinned" data-testid="timeline.banners">
              <UrgentBanner item={urgent[0]} more={urgent.length - 1} onShow={() => show(urgent[0].id)} />
            </div>
          )}
          {above.length > 0 && (
            <OpenAbove count={above.length} muted={muted} onGo={() => scrollTo(articleOf(feed.current!, above[above.length - 1])!)} />
          )}
        </div>
        <div ref={inner} className="feed-inner">
          <FlashContext.Provider value={{ fresh: flashing, flashed }}>
            <GoToContext.Provider value={goToBlock}>
              <SectionsContext.Provider value={sections}>
                <FoldsContext.Provider value={folds}>
                  <FeedRows
                    placed={placed}
                    ready={ready}
                    finishedAt={finishedAt}
                    question={question}
                    fresh={fresh}
                    flashing={flashing}
                    flashed={flashed}
                    writes={writes}
                  />
                </FoldsContext.Provider>
              </SectionsContext.Provider>
            </GoToContext.Provider>
          </FlashContext.Provider>
        </div>
      </div>
      <ScrollBar view={feed} testId="timeline.scrollbar" />
    </div>
  );
});

/**
 * Keeps the timeline at its end, where it stands there, as its content and its own height change, holds
 * what is being read elsewhere in it over a page that is hidden, and counts what is open above its banner.
 * It answers the refs of the timeline, `feed`, of its content, `inner`, and of what is pinned over that,
 * `pins`; the items scrolled out `above`; the handler of the timeline's scroll events; and what scrolls it
 * to a thing.
 */
function useFollowedEnd(data: TimelineData | undefined) {
  const feed = useRef<HTMLDivElement>(null);
  const inner = useRef<HTMLDivElement>(null);
  const pins = useRef<HTMLDivElement>(null);
  const own = useOwnGrowth(feed);
  // The items that can be acted on scrolled out above the banner, by id, in their order.
  const [above, setAbove] = useState<string[]>([]);
  // At the end until the reader scrolls away from it; it opens there.
  const atEnd = useRef(true);
  // The end was let go by the reader's own open, and no scroll has decided it since.
  const released = useRef(false);
  // Where the timeline last put itself, at its end.
  const pinned = useRef<number | null>(null);
  // It was scrolled, and had no size as the event came.
  const unread = useRef(false);
  // Each of these measures nothing without a size: the observer below hears that there is one again.
  const toEnd = () => {
    const element = feed.current!;
    if (!hasSize(element)) return;
    element.scrollTop = element.scrollHeight;
    pinned.current = element.scrollTop;
  };
  const countAbove = () => {
    const element = feed.current!;
    if (!hasSize(element)) return;
    // In the window's pixels, the page's lengths zoomed to them.
    const zoom = pageZoom();
    const top = element.getBoundingClientRect().top + pins.current!.offsetHeight * zoom;
    const ids = [...element.querySelectorAll<HTMLElement>('.feed-inner > .item[data-actionable="true"]')]
      .filter((article) => article.getBoundingClientRect().bottom < top + ABOVE_SLACK * zoom)
      .map((article) => article.dataset.itemId!);
    setAbove((current) => (same(current, ids) ? current : ids));
  };
  const readScroll = () => {
    const element = feed.current!;
    unread.current = !hasSize(element);
    if (unread.current) return;
    released.current = false;
    // A scroll event reports where the timeline stands once the frame is laid out, after the head
    // above it may have been drawn: one where the timeline put itself is its own, not the reader's.
    atEnd.current =
      element.scrollTop === pinned.current || element.scrollHeight - element.scrollTop - element.clientHeight < END_SLACK;
  };
  const onScroll = () => {
    readScroll();
    countAbove();
  };
  // The reader goes to an item or a block, its top to its scroll margin, which clears the banner;
  // `start`, a block's own section's start (sections.ts `landingOf`), stands there in its place. A
  // scroll that moves the timeline no longer follows its end until its scroll events put it back
  // there; one that would not move it fires none, and leaves following as it stands.
  const scrollTo: ScrollTo = (goal, behavior = smoothly(), start = goal) => {
    const element = feed.current!;
    const top = cssPx(start.getBoundingClientRect().top - element.getBoundingClientRect().top) - element.clientTop + element.scrollTop;
    const wanted = top - parseFloat(getComputedStyle(goal).scrollMarginTop);
    const target = Math.min(Math.max(wanted, 0), element.scrollHeight - element.clientHeight);
    if (Math.abs(target - element.scrollTop) < 1) return;
    atEnd.current = false;
    released.current = false;
    element.scrollTo({ top: target, behavior });
  };

  useLayoutEffect(() => {
    if (atEnd.current) toEnd();
    countAbove();
  }, [data]);

  // The timeline's own height changes, as when the head above it is drawn or the window is
  // resized, and nothing scrolls it: at its end, it stays there. Its content grows or shrinks: an
  // arrival keeps it at its end, and the reader's own open or close leaves it where it stands, no
  // longer following its end once that is out of reach, and following it again once their close
  // brings it back. A change of the column's width is a reflow. Nothing but the end moves it in a page
  // in sight, where the browser holds what is being read.
  useLayoutEffect(() => {
    const element = feed.current!;
    const column = inner.current!;
    const place = readPlace(element, column, () => pins.current!.getBoundingClientRect().height);
    let width = column.offsetWidth;
    const observer = new SizeObserver((_, shown) => {
      if (unread.current) readScroll();
      const reflowed = column.offsetWidth !== width;
      width = column.offsetWidth;
      if (own() && !reflowed) {
        const reach = element.scrollHeight - element.scrollTop - element.clientHeight < END_SLACK;
        if (atEnd.current && !reach) {
          atEnd.current = false;
          released.current = true;
        } else if (released.current && reach) {
          atEnd.current = true;
          released.current = false;
        }
      } else if (atEnd.current) toEnd();
      else if (shown) place.putBack();
      countAbove();
      place.note();
    });
    observer.observe(element);
    observer.observe(column);
    element.addEventListener('scroll', place.note, { passive: true });
    return () => {
      observer.disconnect();
      element.removeEventListener('scroll', place.note);
    };
  }, [own]);

  return { feed, inner, pins, above, onScroll, scrollTo };
}

/** What goes to a thing of the timeline by `scrollTo` and flashes it: `show` to a banner's item, `goTo` to an address and `goToBlock` to a segment's block. */
function useJumps(feed: RefObject<HTMLElement | null>, scrollTo: ScrollTo, flash: (key: string) => void, openSection: (key: string) => void) {
  const sayGone = useSayGone();
  // Only an item the timeline draws has a banner.
  const show = (id: string) => {
    scrollTo(articleOf(feed.current!, id)!);
    flash(id);
  };
  // An address jumps: a smooth scroll's first frames, still near the end, read as following it,
  // and the head drawn above the timeline in them would pin it back there. A segment glides.
  // A block of a folded item is laid out under the fold's cut, out of sight: its box is gone to.
  // It answers the scroll made, none where the timeline draws no such item.
  const goTo = ({ item, block }: Omit<Address, 'press'>, behavior: ScrollBehavior = 'instant') => {
    const article = articleOf(feed.current!, item);
    if (article === null) {
      sayGone(GONE.item);
      return undefined;
    }
    const found =
      block === null || article.dataset.folded === 'true'
        ? null
        : article.querySelector<HTMLElement>(`[data-block-id="${CSS.escape(block)}"]`);
    const scroll = () => (found === null ? scrollTo(article, behavior) : scrollTo(found, behavior, landingOf(article, found)));
    scroll();
    flash(found === null ? item : blockKey(item, block!));
    return scroll;
  };
  const goToBlock = (item: string, block: string) => {
    // Its collapsed section opens first, so that the block is drawn to go to.
    flushSync(() => openSection(blockKey(item, block)));
    goTo({ item, block }, smoothly());
  };
  return { show, goTo, goToBlock };
}

/** Goes to the address the timeline is opened at, with `goTo`, on every render, once the timeline as read draws its item and `feed`, which scrolls to it, has a size. */
function useGoToAddress(
  feed: RefObject<HTMLElement | null>,
  address: Address | null,
  data: TimelineData | undefined,
  readAgain: FeedProps['readAgain'],
  reading: boolean,
  goTo: (address: Address) => (() => void) | undefined,
) {
  // The address last gone to: each is gone to once, when the timeline is read, or when it is opened
  // with the timeline on screen, and again at a later press (`use-reached.ts`).
  const reached = useReached();
  // The read an address asked for, its item lacking from the timeline as read, and the last that landed.
  const asked = useRef<Ask | null>(null);
  const [landed, setLanded] = useState<Ask | null>(null);

  useLayoutEffect(() => {
    if (address === null) {
      reached.set(null, undefined);
      asked.current = null;
      return undefined;
    }
    const key = address.block === null ? address.item : blockKey(address.item, address.block);
    if (data === undefined || reached.has(key, address.press)) return undefined;
    if (!data.items.some((item) => item.id === address.item)) {
      if (asked.current?.key !== key) {
        const ask = { key };
        asked.current = ask;
        void readAgain().then(() => setLanded(ask));
      }
      if (landed !== asked.current || reading) return undefined;
    }
    return goOnceSized(feed.current!, () => {
      reached.set(key, address.press);
      return goTo(address);
    });
  });
}

interface UrgentBannerProps {
  item: TimelineItem;
  /** How many other items would have the banner. */
  more: number;
  onShow: () => void;
}

function UrgentBanner({ item, more, onShow }: UrgentBannerProps) {
  const others = `${more} more urgent ${more === 1 ? 'item' : 'items'}`;
  return (
    <button type="button" className="pin-banner" onClick={onShow} data-testid="timeline.banner" data-item-id={item.id}>
      <TriangleAlert className="icon" aria-hidden="true" />
      <span className="what">Urgent</span>
      <span className="title" data-testid="timeline.banner.title">
        <LinkedText text={titleOf(item)} nested />
      </span>
      {more > 0 && (
        <span className="more" role="img" title={others} aria-label={others} data-testid="timeline.banner.more">
          +{more}
        </span>
      )}
      <span className="go" data-testid="timeline.banner.show">
        Show <ArrowDown className="icon" aria-hidden="true" />
      </span>
    </button>
  );
}

interface OpenAboveProps {
  /** How many items that can be acted on are scrolled out above. */
  count: number;
  muted: boolean;
  /** Goes to the nearest. */
  onGo: () => void;
}

function OpenAbove({ count, muted, onGo }: OpenAboveProps) {
  return (
    <button
      type="button"
      className={cn('btn btn-sm open-above', muted ? 'muted' : 'btn-soft')}
      onClick={onGo}
      data-testid="timeline.open-above"
      data-muted={muted}
    >
      <ArrowUp className="icon" aria-hidden="true" />
      {count} open above
    </button>
  );
}

interface TimelineRowProps {
  row: Row;
  /** The items that arrived, and those gone to, flashing. */
  fresh: ReadonlySet<string>;
  flashing: ReadonlySet<string>;
  flashed: (id: string) => void;
  writes: TimelineWrites;
}

function TimelineRow({ row, fresh, flashing, flashed, writes }: TimelineRowProps) {
  if (row.type === 'day') {
    return (
      <div className="divider date" data-testid="timeline.divider.day">
        {row.label}
      </div>
    );
  }
  if (row.type === 'step') {
    return (
      <div className="divider step" data-testid="timeline.divider.step">
        <span className="name">
          <LinkedText text={row.title} />
        </span>
      </div>
    );
  }
  if (row.type === 'conversation') {
    const { conversation } = row;
    return (
      <ConversationItem
        conversation={conversation}
        fresh={fresh.has(conversation.id)}
        onFlashed={() => flashed(conversation.id)}
        onStop={writes.stopConversation}
      />
    );
  }
  return row.item.kind === 'opening' ? (
    <Opening item={row.item} fresh={fresh.has(row.item.id)} flash={flashing.has(row.item.id)} onFlashed={() => flashed(row.item.id)} />
  ) : (
    <Item
      item={row.item}
      fresh={fresh.has(row.item.id)}
      flash={flashing.has(row.item.id)}
      onFlashed={() => flashed(row.item.id)}
      writes={writes}
    />
  );
}

interface FeedRowsProps extends Omit<TimelineRowProps, 'row'> {
  /** The rows of the timeline as read, and what stands under the archive question; none until it is read. */
  placed: Placed | undefined;
  /** The ready box stands at its foot. */
  ready: boolean;
  finishedAt: string | null;
  /** The archive question that stands under Finished. */
  question: TimelineItem | undefined;
}

/** What the timeline holds from its first row to its foot. */
function FeedRows({ placed, ready, finishedAt, question, fresh, flashing, flashed, writes }: FeedRowsProps) {
  return (
    <>
      {placed &&
        rowsOf(placed.rows).map((row) => (
          <TimelineRow key={row.key} row={row} fresh={fresh} flashing={flashing} flashed={flashed} writes={writes} />
        ))}
      {ready && <ProjectReady onResume={writes.resumeProject} />}
      {finishedAt !== null && (
        <div className="divider finished" data-testid="timeline.divider.finished">
          <span>
            <Flag className="icon" aria-hidden="true" />
            Finished · <Time at={finishedAt} format="stamp" testId="timeline.divider.finished.time" />
          </span>
        </div>
      )}
      {question && (
        <Item
          item={question}
          fresh={fresh.has(question.id)}
          flash={flashing.has(question.id)}
          onFlashed={() => flashed(question.id)}
          writes={writes}
        />
      )}
      {placed?.under.map((conversation) => (
        <ConversationItem
          key={conversation.id}
          conversation={conversation}
          fresh={fresh.has(conversation.id)}
          onFlashed={() => flashed(conversation.id)}
          onStop={writes.stopConversation}
        />
      ))}
    </>
  );
}

interface Seen {
  drawn: string[] | undefined;
  fresh: ReadonlySet<string>;
  flashing: ReadonlySet<string>;
}

const without = (keys: ReadonlySet<string>, key: string) => new Set([...keys].filter((other) => other !== key));

/**
 * The items and conversations that arrived since the timeline was first read, among those it
 * draws, `drawn`, by id, `fresh`, and the items and blocks gone to, `flashing`, until each has
 * flashed. The first read flashes nothing.
 */
function useFresh(drawn: string[] | undefined) {
  const [seen, setSeen] = useState<Seen>({ drawn: undefined, fresh: new Set(), flashing: new Set() });
  if (drawn !== undefined && seen.drawn === undefined) {
    setSeen({ ...seen, drawn });
  } else if (drawn !== undefined && seen.drawn !== undefined && !same(drawn, seen.drawn)) {
    const known = new Set(seen.drawn);
    const arrived = drawn.filter((id) => !known.has(id));
    setSeen({ ...seen, drawn, fresh: new Set([...seen.fresh, ...arrived]) });
  }
  const flashed = (key: string) =>
    setSeen((current) => ({ ...current, fresh: without(current.fresh, key), flashing: without(current.flashing, key) }));
  const flash = (key: string) => {
    flashed(key);
    // Back on two frames later, once a frame has been drawn without it, so its animation starts again.
    requestAnimationFrame(() =>
      requestAnimationFrame(() => setSeen((current) => ({ ...current, flashing: new Set([...current.flashing, key]) }))),
    );
  };
  return { fresh: seen.fresh, flashing: seen.flashing, flashed, flash };
}

function same(left: string[], right: string[]): boolean {
  return left.length === right.length && left.every((id, index) => id === right[index]);
}
