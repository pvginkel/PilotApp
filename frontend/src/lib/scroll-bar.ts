/**
 * The event a pane's drawn scrollbar (`components/shared/scroll-bar.tsx`) sends its pane when it is
 * pressed: the bar stands beside the pane, so that a press on it is no press in the pane, and a pane
 * that follows its end takes this one as such a press (use-sticky-bottom.ts).
 */
export const BAR_PRESS = 'scrollbar-press';

/**
 * Whether the last pointer was a finger, a coarse primary pointer until one is heard: read on the
 * window before any bar hears its own press, so that a touch has the bars out of the hit test
 * before its next one.
 */
let touch = window.matchMedia('(pointer: coarse)').matches;
const listeners = new Set<(touch: boolean) => void>();

function sense(event: PointerEvent): void {
  const now = event.pointerType === 'touch';
  if (now === touch) return;
  touch = now;
  listeners.forEach((listener) => listener(touch));
}

/**
 * Calls `listener` with whether the last pointer was a finger, now and whenever that changes;
 * returns its removal.
 */
export function onTouch(listener: (touch: boolean) => void): () => void {
  if (listeners.size === 0) {
    window.addEventListener('pointerdown', sense, { capture: true, passive: true });
    window.addEventListener('pointermove', sense, { capture: true, passive: true });
  }
  listeners.add(listener);
  listener(touch);
  return () => {
    listeners.delete(listener);
    if (listeners.size > 0) return;
    window.removeEventListener('pointerdown', sense, { capture: true });
    window.removeEventListener('pointermove', sense, { capture: true });
  };
}
