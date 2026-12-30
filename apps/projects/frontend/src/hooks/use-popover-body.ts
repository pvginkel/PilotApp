/**
 * The scrolling body of a popover that a landing opens and goes to a place in, the plan's (plan-popover.tsx)
 * and the notes' (plan-notes.tsx). The popover tells that it is open, and hands its body over, only once it
 * has a size: where the page is hidden, as that is shown. Until then nothing reads its body, and what goes to
 * a place in it waits.
 */

import { useCallback, useLayoutEffect, useRef } from 'react';
import { onceSized } from 'pilot-ui';

/** Calls `then` with the list a landing goes to a place in, at once where it can be measured, else once it can, and one time alone; answers what calls it off. */
export type OnceMeasured = (then: (list: HTMLElement) => void) => () => void;

interface PopoverBody {
  /** The popover's own: it has opened, and has its height. */
  onOpened: (body: HTMLElement) => void;
  onceOpened: OnceMeasured;
}

/** The body of a popover that its caller keeps `open`. */
export function usePopoverBody(open: boolean): PopoverBody {
  const body = useRef<HTMLElement | null>(null);
  const waiting = useRef<((body: HTMLElement) => void) | null>(null);
  // Of a popover that closed nothing is left to go to: the next one tells of its own.
  useLayoutEffect(
    () => () => {
      body.current = null;
    },
    [open],
  );
  const onOpened = useCallback((own: HTMLElement) => {
    const then = waiting.current;
    waiting.current = null;
    body.current = own;
    then?.(own);
  }, []);
  const onceOpened = useCallback((then: (body: HTMLElement) => void) => {
    const own = body.current;
    if (own !== null) return onceSized(own, () => then(own));
    waiting.current = then;
    return () => {
      waiting.current = null;
    };
  }, []);
  return { onOpened, onceOpened };
}
