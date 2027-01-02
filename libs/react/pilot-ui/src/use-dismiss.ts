/**
 * How a menu or a popover closes: on a press outside it, which does nothing else, and on Esc while
 * it is the top-most. A press in the page around this one's frame (page-around.ts) is outside it too,
 * and does there what it does.
 */

import { useEffect, useRef, type RefObject } from 'react';
import { useEscape } from './escape';
import { onPressAround } from './page-around';

/**
 * While `open`, a press outside the element the ref is put on, or Esc when it is the top-most
 * open thing of `layer`, calls `close`. The press's click reaches nothing.
 */
export function useDismiss(layer: number, open: boolean, close: () => void): RefObject<HTMLDivElement | null> {
  const anchor = useRef<HTMLDivElement>(null);
  useEscape(layer, open, close);
  useEffect(() => {
    if (!open) return undefined;
    const onPress = (event: PointerEvent) => {
      if (anchor.current?.contains(event.target as Node)) return;
      close();
      // Only the main button's press ends in a click: a right or middle one's would leave the
      // take armed for the next click with no press before it, a key's on a focused button.
      if (event.button === 0) takeClick();
    };
    document.addEventListener('pointerdown', onPress);
    const stop = onPressAround(close);
    return () => {
      document.removeEventListener('pointerdown', onPress);
      stop();
    };
  }, [open, close]);
  return anchor;
}

/**
 * Takes the click of the main button's press in progress before anything hears it. A press that
 * ends in no click, a scroll's, leaves the next press its own.
 */
function takeClick(): void {
  const drop = () => {
    document.removeEventListener('click', take, true);
    document.removeEventListener('pointercancel', drop, true);
    document.removeEventListener('pointerdown', drop, true);
  };
  const take = (event: MouseEvent) => {
    drop();
    event.preventDefault();
    event.stopPropagation();
  };
  document.addEventListener('click', take, true);
  document.addEventListener('pointercancel', drop, true);
  document.addEventListener('pointerdown', drop, true);
}
