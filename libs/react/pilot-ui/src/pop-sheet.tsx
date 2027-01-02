/**
 * The popover frame (F69.1), which whatever stands over a screen takes with its chrome unchanged
 * (F176.1, F177.1): a sheet on the side's tint, a 1 px edge, its radius and the large shadow, with
 * a head over what it holds — an arrow back where it has one, its titles, the title in the base
 * size and semibold, its buttons level with the title's line, its cross and the head's last line —
 * padded 8 by 16 px, a rule under it. Its place and its size are its user's. One that closes is a
 * dialog: its cross, Esc and a press outside it close it, the press doing what it does, one in the page
 * around this one's frame too (page-around.ts), and so does a click on what opened it, a press there or
 * on a toast leaving it open; it takes the focus as it opens, and again as what it shows changes, where
 * the focus is not in it, and gives it back as it closes to what had it before where the focus is lost
 * then and that is not under an `inert`, what lies under it staying where it was scrolled. One that
 * does not close, standing on its page, has none of these.
 */

import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { X } from 'lucide-react';
import { cn } from './cn';
import { LAYERS, useEscape } from './escape';
import { onPressAround } from './page-around';

interface PopSheetProps {
  /** Its place and its size: its user's classes. */
  className: string;
  /** Its head's class of its user's, for what the head holds. */
  headClassName?: string;
  /** Before its titles: the arrow back. */
  back?: ReactNode;
  /** Its head's titles: the title and the line under it. */
  titles: ReactNode;
  /** Its head's buttons, before its cross. */
  acts?: ReactNode;
  /** Its head's last line, after its cross. */
  last?: ReactNode;
  /** Closes it: its cross, Esc and a press outside it. None for one standing on its page. */
  onClose?: () => void;
  /** What opened it, pressed again: a press there is not outside it, and its click closes it. */
  opener?: (target: Element) => boolean;
  /** What it shows, by a key of its own: it takes the focus again as that changes. */
  showing?: string;
  /** Its own; its head's is `<testId>.head` and its cross's `<testId>.close`. */
  testId: string;
  children: ReactNode;
}

export function PopSheet({
  className,
  headClassName,
  back = null,
  titles,
  acts = null,
  last = null,
  onClose,
  opener,
  showing,
  testId,
  children,
}: PopSheetProps) {
  const closes = onClose !== undefined;
  const sheet = useRef<HTMLElement>(null);
  const titlesId = useId();
  const [had] = useState(() => document.activeElement);
  useEffect(() => {
    if (!closes || sheet.current!.contains(document.activeElement)) return;
    sheet.current!.focus({ preventScroll: true });
  }, [closes, showing]);
  useEffect(
    () => () => {
      if (!closes || !(had instanceof HTMLElement) || !had.isConnected) return;
      // A press outside it gives the focus to what it pressed.
      if (!focusLost() || had.closest('[inert]') !== null) return;
      // What lies under it scrolls while it is open: it stays where it was left.
      had.focus({ preventScroll: true });
    },
    [closes, had],
  );
  const closing = useRef(onClose);
  const opens = useRef(opener);
  useEffect(() => {
    closing.current = onClose;
    opens.current = opener;
  });
  useEffect(() => {
    if (!closes) return undefined;
    const outside = (event: Event) => !sheet.current!.contains(event.target as Node) && (event.target as Element).closest('[data-toast-id]') === null;
    const own = (event: Event) => opens.current?.(event.target as Element) ?? false;
    const press = (event: PointerEvent) => {
      if (outside(event) && !own(event)) closing.current!();
    };
    // Before its opener's own handler hears it.
    const click = (event: MouseEvent) => {
      if (!outside(event) || !own(event) || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      event.stopPropagation();
      closing.current!();
    };
    document.addEventListener('pointerdown', press);
    document.addEventListener('click', click, true);
    const stop = onPressAround(() => closing.current!());
    return () => {
      document.removeEventListener('pointerdown', press);
      document.removeEventListener('click', click, true);
      stop();
    };
  }, [closes]);
  useEscape(LAYERS.sheet, closes, () => closing.current!());

  return (
    <section
      ref={sheet}
      className={cn('pop-sheet', className)}
      role={closes ? 'dialog' : undefined}
      aria-labelledby={titlesId}
      tabIndex={-1}
      data-testid={testId}
    >
      <div className={cn('pop-head', headClassName)} data-testid={`${testId}.head`}>
        {back}
        <div id={titlesId} className="titles">
          {titles}
        </div>
        {acts}
        {closes && (
          <button
            type="button"
            className="btn btn-ghost btn-sm btn-icon"
            onClick={onClose}
            title="Close (Esc)"
            aria-label="Close"
            data-testid={`${testId}.close`}
          >
            <X className="icon" aria-hidden="true" />
          </button>
        )}
        {last}
      </div>
      {children}
    </section>
  );
}

/** No element has the focus, or the one that has it lies under what an `inert` takes out. */
export function focusLost(): boolean {
  const active = document.activeElement;
  return active === null || active === document.body || active.closest('[inert]') !== null;
}
