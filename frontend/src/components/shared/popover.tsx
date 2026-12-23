/**
 * A popover that drops from its button (the mockup's `.plan-pop`): it closes on a press outside
 * it, on Esc, on its button, and on an action in it that calls `close`; it scrolls inside what
 * holds it, the window or the pane that scrolls it, opening above its button where it does not fit
 * below and has more room there, and moves in where it would run past the window's right or left edge.
 * Given `open`, it is its caller's to open, as a landing in the plan opens the plan's (F185.6).
 */

import { useCallback, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { ScrollBar } from '@/components/shared/scroll-bar';
import { useDismiss } from '@/hooks/use-dismiss';
import type { EscapeLayer } from '@/lib/keys';
import { cn } from '@/lib/utils';
import { cssPx } from '@/lib/zoom';

interface PopoverProps {
  /** The popover's accessible name. */
  label: string;
  /** The class of the box that holds the button and the popover. */
  anchorClassName?: string;
  className: string;
  testId: string;
  /** Where it stands in Esc's order; a popover of a head's, the plan's rank. */
  layer?: EscapeLayer;
  trigger: (state: { open: boolean; toggle: () => void }) => ReactNode;
  /** Called with the popover's scrolling body once it has opened and has its height. */
  onOpened?: (popover: HTMLElement) => void;
  /** Whether it is open, where its caller keeps it, told of each open and close asked by `onOpenChange`. */
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  children: ReactNode | ((close: () => void) => ReactNode);
}

/** The popover's distance from its button, and the least it keeps from its bounds' edge, in pixels. */
const GAP = 6;
const EDGE = 12;

export function Popover({ label, anchorClassName, className, testId, layer = 'plan', trigger, onOpened, open: kept, onOpenChange, children }: PopoverProps) {
  const [own, setOwn] = useState(false);
  const open = kept ?? own;
  const setOpen = onOpenChange ?? setOwn;
  const close = useCallback(() => setOpen(false), [setOpen]);
  const anchor = useDismiss(layer, open, close);
  const pop = useRef<HTMLDivElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const opened = useRef(onOpened);
  useLayoutEffect(() => {
    opened.current = onOpened;
  });

  // It runs to 12px short of its bounds' edge, and scrolls past that.
  useLayoutEffect(() => {
    const own = pop.current;
    if (!open || !own) return;
    const bounds = boundsOf(own);
    const below = cssPx(bounds.bottom - own.getBoundingClientRect().top) - EDGE;
    const above = cssPx(own.parentElement!.getBoundingClientRect().top - bounds.top) - GAP - EDGE;
    const up = own.scrollHeight > below && above > below;
    if (up) {
      own.style.top = 'auto';
      own.style.bottom = `calc(100% + ${GAP}px)`;
    }
    own.style.maxHeight = `${up ? above : below}px`;
    // It keeps 12px short of the window's right edge, as one whose button stands at a line's end
    // would not, never moving past its left; one wider than what its button has to its left, which
    // would run past the left edge, stands 12px inside it.
    const box = own.getBoundingClientRect();
    const left = cssPx(box.left);
    const past = left < 0 ? left - EDGE : Math.min(cssPx(box.right - window.innerWidth) + EDGE, left - EDGE);
    if (left < 0 || past > 0) own.style.transform = `translateX(${-past}px)`;
    opened.current?.(body.current!);
  }, [open]);

  return (
    <div className={cn('popover-anchor', anchorClassName)} ref={anchor}>
      {trigger({ open, toggle: () => setOpen(!open) })}
      {open && (
        <div ref={pop} className={cn('popover', className)} role="dialog" aria-label={label} data-testid={testId}>
          <div ref={body} className="popover-body scroll-view" data-testid={`${testId}.body`}>
            {typeof children === 'function' ? children(close) : children}
          </div>
          <ScrollBar view={body} testId={`${testId}.scrollbar`} />
        </div>
      )}
    </div>
  );
}

/** The box a popover is seen in: the nearest pane that scrolls it, else the window. */
function boundsOf(element: HTMLElement): { top: number; bottom: number } {
  for (let pane = element.parentElement; pane !== null; pane = pane.parentElement) {
    const { overflowY } = getComputedStyle(pane);
    if (overflowY === 'auto' || overflowY === 'scroll') return pane.getBoundingClientRect();
  }
  return { top: 0, bottom: window.innerHeight };
}
