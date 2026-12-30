/**
 * A pane's drawn scrollbar (P-269): the pane hides its own (`scroll-view`), and this one floats over
 * its right edge, the pane's sibling in a positioned box that holds both, taking none of its width,
 * so that nothing reflows as it shows. The pane scrolls as the browser scrolls it, by the wheel, a
 * touch, the keys and a script alike.
 *
 * It is drawn while the pane's content overflows it, and shows while the mouse is over what holds
 * it, the focus is in that from the keyboard, its thumb is dragged, and for 800 ms after any scroll,
 * so that a touch screen shows it too; its thumb widens under the mouse. The thumb is dragged with
 * the mouse or a pen, a press on the track pages towards it, and the wheel over the bar scrolls the
 * pane, the wheel's event sent on to the pane. A press on the bar sends the pane `BAR_PRESS`.
 *
 * To a finger it only shows where the pane stands (P-378 §18): after a touch, and from the start
 * where the primary pointer is coarse, it is out of the hit test (`data-touch`), so that a finger
 * on its strip, its thumb included, pans the pane, and the first touch of a back swipe from the
 * window's edge neither pages nor drags; a move of the mouse or a pen gives it back. A touch that
 * still lands on it, the first after the mouse, is ignored.
 *
 * In a page that is hidden the pane has no size, and the bar stands as it was.
 */

import { useEffect, useRef, type RefObject } from 'react';
import { hasSize, SizeObserver } from './measure';
import { smoothly } from './motion';
import { cssPx, pageZoom } from './zoom';

/**
 * The event a pane's bar sends the pane when it is pressed: the bar stands beside the pane, so that a press
 * on it is no press in the pane, and a pane that follows its end takes this one as such a press.
 */
export const BAR_PRESS = 'scrollbar-press';

/** The thumb's least length, in pixels. */
const MIN_THUMB = 32;
/** How long the bar shows after a scroll, in milliseconds. */
const SHOWN_AFTER_SCROLL = 800;
/** What a press on the track scrolls, as a share of the pane's height. */
const PAGE = 0.875;
/** A wheel's line, where the wheel counts in lines, in pixels. */
const LINE = 40;

interface ScrollBarProps {
  /** The pane it scrolls: its sibling. */
  view: RefObject<HTMLElement | null>;
  testId: string;
}

/**
 * Whether the last pointer was a finger, a coarse primary pointer until one is heard, from the first
 * bar on: read on the window before any bar hears its own press, so that a touch has the bars out of
 * the hit test before its next one.
 */
let touch: boolean | undefined;
const listeners = new Set<(touch: boolean) => void>();

function sense(event: PointerEvent): void {
  const now = event.pointerType === 'touch';
  if (now === touch) return;
  touch = now;
  listeners.forEach((listener) => listener(now));
}

/**
 * Calls `listener` with whether the last pointer was a finger, now and whenever that changes;
 * returns its removal.
 */
function onTouch(listener: (touch: boolean) => void): () => void {
  if (listeners.size === 0) {
    window.addEventListener('pointerdown', sense, { capture: true, passive: true });
    window.addEventListener('pointermove', sense, { capture: true, passive: true });
  }
  touch ??= window.matchMedia('(pointer: coarse)').matches;
  listeners.add(listener);
  listener(touch);
  return () => {
    listeners.delete(listener);
    if (listeners.size > 0) return;
    window.removeEventListener('pointerdown', sense, { capture: true });
    window.removeEventListener('pointermove', sense, { capture: true });
  };
}

/**
 * The wheel over the bar: the pane hears it as if it were over it, and what none of its listeners
 * cancels scrolls it, since an event a script sends scrolls nothing itself.
 */
function forwardWheel(pane: HTMLElement, event: WheelEvent) {
  if (event.ctrlKey) return;
  event.preventDefault();
  event.stopPropagation();
  const { deltaX, deltaY, deltaZ, deltaMode, clientX, clientY, screenX, screenY, shiftKey, altKey, metaKey } = event;
  const forwarded = new WheelEvent('wheel', {
    bubbles: true,
    cancelable: true,
    deltaX,
    deltaY,
    deltaZ,
    deltaMode,
    clientX,
    clientY,
    screenX,
    screenY,
    shiftKey,
    altKey,
    metaKey,
  });
  if (!pane.dispatchEvent(forwarded)) return;
  // A delta in pixels is the window's, a line the page's.
  const unit = deltaMode === WheelEvent.DOM_DELTA_PIXEL ? 1 / pageZoom() : deltaMode === WheelEvent.DOM_DELTA_LINE ? LINE : pane.clientHeight;
  pane.scrollBy({ top: deltaY * unit });
}

export function ScrollBar({ view, testId }: ScrollBarProps) {
  const bar = useRef<HTMLDivElement>(null);
  const thumb = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const pane = view.current!;
    const track = bar.current!;
    const grip = thumb.current!;
    let frame = 0;
    let fade = 0;
    let drag: { from: number; top: number } | null = null;

    const place = () => {
      frame = 0;
      if (!hasSize(pane)) return;
      const { scrollTop, scrollHeight, clientHeight } = pane;
      const over = scrollHeight - clientHeight;
      track.hidden = over < 1;
      if (track.hidden) return;
      const length = track.clientHeight;
      const size = Math.min(length, Math.max(MIN_THUMB, (length * clientHeight) / scrollHeight));
      grip.style.height = `${size}px`;
      grip.style.transform = `translateY(${Math.min(1, scrollTop / over) * (length - size)}px)`;
    };
    const schedule = () => {
      if (frame === 0) frame = requestAnimationFrame(place);
    };

    const onScroll = () => {
      schedule();
      track.toggleAttribute('data-scrolled', true);
      clearTimeout(fade);
      fade = window.setTimeout(() => track.toggleAttribute('data-scrolled', false), SHOWN_AFTER_SCROLL);
    };

    const onPress = (event: PointerEvent) => {
      if (event.button !== 0 || event.pointerType === 'touch') return;
      // No selection starts and the focus stays where it is, as on a press on the browser's bar.
      event.preventDefault();
      pane.dispatchEvent(new Event(BAR_PRESS));
      if (event.target === grip) {
        drag = { from: event.clientY, top: pane.scrollTop };
        track.setPointerCapture(event.pointerId);
        track.toggleAttribute('data-dragging', true);
        return;
      }
      const above = event.clientY < grip.getBoundingClientRect().top;
      pane.scrollBy({ top: (above ? -PAGE : PAGE) * pane.clientHeight, behavior: smoothly() });
    };
    const onMove = (event: PointerEvent) => {
      if (drag === null) return;
      const room = track.clientHeight - grip.offsetHeight;
      if (room <= 0) return;
      pane.scrollTop = drag.top + (cssPx(event.clientY - drag.from) * (pane.scrollHeight - pane.clientHeight)) / room;
    };
    const onRelease = () => {
      drag = null;
      track.toggleAttribute('data-dragging', false);
    };

    const onWheel = (event: WheelEvent) => forwardWheel(pane, event);

    // The pane's height and its content's: each child of the pane is watched, those it gains too, and one
    // that goes out of sight in a pane that is in it.
    const sizes = new SizeObserver(schedule);
    const watch = () => {
      sizes.disconnect();
      sizes.observe(pane);
      sizes.observe(track);
      for (const child of pane.children) sizes.observe(child, { judgedBy: pane });
    };
    watch();
    const children = new MutationObserver(watch);
    children.observe(pane, { childList: true });
    const stopTouch = onTouch((touch) => track.toggleAttribute('data-touch', touch));

    pane.addEventListener('scroll', onScroll, { passive: true });
    track.addEventListener('pointerdown', onPress);
    track.addEventListener('pointermove', onMove);
    track.addEventListener('lostpointercapture', onRelease);
    track.addEventListener('wheel', onWheel, { passive: false });
    return () => {
      cancelAnimationFrame(frame);
      clearTimeout(fade);
      sizes.disconnect();
      children.disconnect();
      stopTouch();
      pane.removeEventListener('scroll', onScroll);
      track.removeEventListener('pointerdown', onPress);
      track.removeEventListener('pointermove', onMove);
      track.removeEventListener('lostpointercapture', onRelease);
      track.removeEventListener('wheel', onWheel);
    };
  }, [view]);

  return (
    <div ref={bar} className="scrollbar" aria-hidden="true" hidden data-testid={testId}>
      <div ref={thumb} className="scrollbar-thumb" data-testid={`${testId}.thumb`} />
    </div>
  );
}
