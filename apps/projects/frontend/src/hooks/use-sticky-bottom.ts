/**
 * Sticky-bottom scroll, after DesignAssistant's chat (portal/src/components/workspace/
 * chat-message-list.tsx, `useStickyBottom`): pins the scroll container to the bottom, and keeps
 * pinning as an arrival grows the inner wrapper — a reply streaming in token by token, a tool's
 * result, a fold settling. The reader scrolling up stops the pinning until they scroll back down.
 *
 * An observer of the wrapper's border box covers first paint and every later change, its
 * padding's too: the chat's is the height of the composer over its foot (project-chat.tsx), so
 * that a composer growing as it is typed in keeps a pinned view at its end. The reader's own
 * open or close of something in it (use-own-growth.ts) is not pinned: the view stays where it
 * stands, so what they opened grows downward, and it goes on pinning only if the end is still in
 * reach; their close that puts the view at the end again, of an open that let go of it, pins
 * again. A change of the wrapper's width is a reflow, never the reader's own. A second observer
 * watches the container's own height: a pinned view that gets shorter — a phone's keyboard opening
 * under `interactive-widget=resizes-content`, a window made shorter — keeps its scroll offset, which
 * leaves its end below the view, so it is pinned again; a view not pinned keeps its place.
 *
 * Only the reader's own input lets go of the bottom: the wheel or a key moving up, a key only while
 * its screen is in view (F160.5), a scroll while a finger or pointer is down (a drag on the
 * scrollbar, a selection), or an open that takes the end out of reach. The drawn scrollbar stands beside the container: a press on it comes as its
 * `BAR_PRESS`, the wheel over it as the container's own wheel (pilot-ui's scroll-bar.tsx). A scroll event alone is not taken as the reader's: when the content shrinks —
 * a table's columns rebalancing as a reply streams — the browser clamps the view, and the event
 * for that comes a frame later, often after the next delta has grown the content again, when it
 * looks just like a scroll up. DesignAssistant's hook let go there. A scroll down into the bottom
 * picks the pinning up again.
 *
 * In a page that is hidden nothing has a size, and the view goes to its end as the page is shown. A
 * scroll whose event comes only after the hiding is read then too, ahead of that.
 *
 * It answers whether it pins now, `stuck`. In test mode each pin is the `ui_state`
 * `<scope>.scroll`, `{scrollTop, reason}`, the first `initial` and a shorter view's `shrink`, and
 * each change of pinning `<scope>.sticky`, `{stuck}`.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { BAR_PRESS, hasSize, SizeObserver, useInView } from 'pilot-ui';
import { useOwnGrowth } from '@/hooks/use-own-growth';
import { isTestMode } from '@/lib/config/test-mode';
import { endUiState } from '@/lib/test/ui-state';

/** Pixels from the bottom within which the view counts as stuck to it. */
const STICKY_THRESHOLD_PX = 32;

/** The keys that scroll a page up. */
const UP_KEYS = new Set(['ArrowUp', 'PageUp', 'Home']);

const editable = (el: EventTarget | null) =>
  el instanceof HTMLElement && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));

/** How far the view's end is below it, in pixels. */
const distance = (container: HTMLElement) => container.scrollHeight - container.scrollTop - container.clientHeight;

/**
 * Follows the reader's own input on `container`, which lets go of the bottom, or picks it up again
 * by a scroll down into it; answers what takes its listeners off, and what reads a scroll that came
 * where the container had no size, once it has one.
 */
function followInput(container: HTMLElement, inViewRef: React.RefObject<boolean>, setStuck: (stuck: boolean) => void): { off: () => void; readScroll: () => void } {
  let held = 0;
  let lastTop = container.scrollTop;
  // The reader asks to go up, and the chat scrolls at all. (The wheel's scroll can come before
  // its event, so where the view is now says nothing.)
  const up = () => {
    if (container.scrollHeight > container.clientHeight + 1) setStuck(false);
  };

  // A drag decides by where it is; otherwise only a scroll down into the bottom picks the pinning
  // up again, for a smooth scroll up starts out near the bottom too.
  const follow = (dragged: boolean) => {
    const top = container.scrollTop;
    const near = distance(container) <= STICKY_THRESHOLD_PX;
    if (dragged) setStuck(near);
    else if (near && top > lastTop) setStuck(true);
    lastTop = top;
  };
  // The scroll that is still to be read, none while there is none.
  let unread: { dragged: boolean } | null = null;
  const onScroll = () => {
    if (hasSize(container)) follow(held > 0);
    else unread = { dragged: held > 0 };
  };
  const readScroll = () => {
    if (unread !== null) follow(unread.dragged);
    unread = null;
  };
  const onWheel = (e: WheelEvent) => {
    if (e.deltaY < 0) up();
  };
  // A key scrolls the chat only from inside it, or with nothing focused once it was clicked.
  const onKey = (e: KeyboardEvent) => {
    const t = e.target;
    if (!inViewRef.current || editable(t) || !(t === document.body || (t instanceof Node && container.contains(t)))) return;
    if (UP_KEYS.has(e.key) || (e.key === ' ' && e.shiftKey)) up();
  };
  const press = () => (held += 1);
  const release = () => (held = Math.max(0, held - 1));

  container.addEventListener('scroll', onScroll, { passive: true });
  container.addEventListener('wheel', onWheel, { passive: true });
  container.addEventListener('pointerdown', press);
  container.addEventListener(BAR_PRESS, press);
  container.addEventListener('touchstart', press, { passive: true });
  // Let go anywhere: a drag leaves the container.
  window.addEventListener('pointerup', release);
  window.addEventListener('pointercancel', release);
  window.addEventListener('touchend', release);
  window.addEventListener('touchcancel', release);
  window.addEventListener('keydown', onKey);
  const off = () => {
    container.removeEventListener('scroll', onScroll);
    container.removeEventListener('wheel', onWheel);
    container.removeEventListener('pointerdown', press);
    container.removeEventListener(BAR_PRESS, press);
    container.removeEventListener('touchstart', press);
    window.removeEventListener('pointerup', release);
    window.removeEventListener('pointercancel', release);
    window.removeEventListener('touchend', release);
    window.removeEventListener('touchcancel', release);
    window.removeEventListener('keydown', onKey);
  };
  return { off, readScroll };
}

export function useStickyBottom(
  containerRef: React.RefObject<HTMLDivElement | null>,
  wrapperRef: React.RefObject<HTMLDivElement | null>,
  scope: string,
): { stick: () => void; unstick: () => void; stuck: boolean } {
  const stickToBottomRef = useRef(true);
  // The pinning was let go by the reader's own open, and nothing has decided it since.
  const releasedRef = useRef(false);
  const pinnedRef = useRef(false);
  const [stuckNow, setStuckNow] = useState(true);
  const own = useOwnGrowth(containerRef);
  const inView = useInView();
  const inViewRef = useRef(inView);
  useEffect(() => {
    inViewRef.current = inView;
  });

  const setStuck = useCallback(
    (stuck: boolean) => {
      releasedRef.current = false;
      if (stickToBottomRef.current === stuck) return;
      stickToBottomRef.current = stuck;
      setStuckNow(stuck);
      if (isTestMode()) endUiState(`${scope}.sticky`, { stuck });
    },
    [scope],
  );

  const pinToBottom = useCallback(
    (reason: 'initial' | 'resize' | 'shrink' | 'stick') => {
      const container = containerRef.current;
      if (!container || !hasSize(container)) return;
      container.scrollTop = container.scrollHeight;
      if (isTestMode()) endUiState(`${scope}.scroll`, { scrollTop: container.scrollTop, reason });
    },
    [containerRef, scope],
  );

  /** Pins to the bottom, now or as the page is shown, and resumes pinning: the reader sent a message. */
  const stick = useCallback(() => {
    setStuck(true);
    pinToBottom('stick');
  }, [pinToBottom, setStuck]);

  /** Stops pinning until the reader scrolls back down: they asked for what is above. */
  const unstick = useCallback(() => setStuck(false), [setStuck]);

  useEffect(() => {
    const container = containerRef.current;
    const wrapper = wrapperRef.current;
    if (!container || !wrapper) return;

    const { off, readScroll } = followInput(container, inViewRef, setStuck);
    let width = wrapper.offsetWidth;
    const observer = new SizeObserver(() => {
      readScroll();
      const reflowed = wrapper.offsetWidth !== width;
      width = wrapper.offsetWidth;
      if (own() && !reflowed) {
        const near = distance(container) <= STICKY_THRESHOLD_PX;
        if (stickToBottomRef.current && !near) {
          setStuck(false);
          releasedRef.current = true;
        } else if (releasedRef.current && near) setStuck(true);
        return;
      }
      if (!stickToBottomRef.current) return;
      pinToBottom(pinnedRef.current ? 'resize' : 'initial');
      pinnedRef.current = true;
    });
    observer.observe(wrapper, { box: 'border-box' });
    let height = container.clientHeight;
    const view = new SizeObserver(() => {
      const shorter = container.clientHeight < height;
      height = container.clientHeight;
      if (shorter && stickToBottomRef.current) pinToBottom('shrink');
    });
    view.observe(container);

    return () => {
      off();
      observer.disconnect();
      view.disconnect();
    };
  }, [containerRef, wrapperRef, pinToBottom, setStuck, own]);

  return { stick, unstick, stuck: stuckNow };
}
