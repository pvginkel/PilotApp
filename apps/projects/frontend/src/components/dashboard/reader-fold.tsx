/**
 * What opens in the reader (F165.5; the mockup's `foldable` and `block`): a long text, which shows its first
 * lines and fades out at its foot, opened in place by its title, by its fade, or by a control of its own, and
 * folded again by the first and the last; and a line with all of it under it. None has a scrollbar.
 *
 * A folded text stays on the page, for the browser's search. What is past its first lines is out of the
 * layout, `hidden="until-found"`, and the browser says as it goes to a hit there; lines cut off at the fold's
 * height are laid out, and a hit in them, or the focus gone to a link there, scrolls the text inside its
 * fold, which the reader says in the same way (`use-reader-scroll.ts`). Either opens the text at once, so
 * that the browser finds what it goes to where it then stands. What is open names the height it folds to, for
 * the conversation's kept scroll (`use-kept-scroll.ts`).
 */

import { useCallback, useContext, useEffect, useLayoutEffect, useRef, type ReactNode, type RefCallback } from 'react';
import { flushSync } from 'react-dom';
import { ChevronDown, ChevronRight } from 'lucide-react';
import { ReaderOpenedContext, useOpened, type TextFold } from '@/hooks/use-reader-folds';
import { foldHeight, FOLDS, type FoldKind } from '@/lib/dashboard/reader-folds';
import type { Place } from '@/lib/dashboard/reader-texts';
import { cn } from '@/lib/utils';
import { TranscriptSign } from './transcript-sign';

// ------------------------------------------------------------------ out of sight

/** The ref of an element that opens, `onFound` called as the browser's search goes to a hit in it that is out of sight. */
function useFound(onFound: () => void): RefCallback<HTMLElement> {
  const found = useRef(onFound);
  useEffect(() => {
    found.current = onFound;
  });
  return useCallback((element: HTMLElement) => {
    const open = () => flushSync(() => found.current());
    element.addEventListener('beforematch', open);
    return () => element.removeEventListener('beforematch', open);
  }, []);
}

/** What stands out of sight until it is `open`, but for the browser's search (`hidden="until-found"`, which React writes no value of). */
function Past({ open, children }: { open: boolean; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (open) box.current!.removeAttribute('hidden');
    else box.current!.setAttribute('hidden', 'until-found');
  }, [open]);
  return (
    <div ref={box} className={cn('rd-past', open && 'stands-open')} data-folds-to={0}>
      {children}
    </div>
  );
}

// ------------------------------------------------------------------ a long text

interface FoldedProps {
  fold: TextFold;
  kind: FoldKind | null;
  /** The server cut it, and the rest of it is yet to come. */
  cut: boolean;
  first: ReactNode;
  /** What is past its first lines; none where it is all in them. */
  rest?: ReactNode;
  /** Its fade is what opens it alone, with no title over it and no control beside it. */
  alone?: boolean;
  className?: string;
}

/** A text at its fold: its first lines, then the rest, a fade at its foot where there is more. */
export function Folded({ fold: { long, open, turn, first: firstRef }, kind, cut, first, rest = null, alone = false, className }: FoldedProps) {
  const found = useFound(() => turn(true));
  const lines = kind === null ? undefined : { lineHeight: `${FOLDS[kind].height}px`, maxHeight: open ? undefined : foldHeight(kind) };
  const folded = long && !open;
  return (
    <div className={cn('rd-fold', folded && 'folded', className)} data-testid="dashboard.reader.fold">
      <div ref={found} className={cn('rd-clip', open ? long && kind !== null && 'stands-open' : 'shut')} style={lines} data-folds-to={kind === null ? undefined : foldHeight(kind)}>
        <div ref={firstRef}>{first}</div>
        {rest !== null && <Past open={open}>{rest}</Past>}
        {cut && open && <Waits />}
      </div>
      {folded && <button type="button" className="rd-fade" title="Show all" {...(alone ? { 'aria-label': 'Show all' } : { 'aria-hidden': true, tabIndex: -1 })} onClick={() => turn(true)} data-testid="dashboard.reader.fade" />}
    </div>
  );
}

/** What stands under an opened text whose rest is yet to come. */
function Waits() {
  return (
    <p className="rd-quiet rd-waits" data-testid="dashboard.reader.waits">
      {useContext(ReaderOpenedContext)!.waits}
    </p>
  );
}

/** The title over a text, which opens it and folds it again where it is long; `size`, how long it is. */
export function FoldTitle({ fold: { long, open, turn }, size = null, children }: { fold: TextFold; size?: string | null; children: ReactNode }) {
  const title = (
    <>
      <ChevronRight className="icon" aria-hidden="true" />
      {children}
      {size !== null && <span className="size">{size}</span>}
    </>
  );
  return long ? (
    <button type="button" className={cn('rd-head', open && 'opened')} aria-expanded={open} onClick={() => turn(!open)}>
      {title}
    </button>
  ) : (
    <div className="rd-head short">{title}</div>
  );
}

/** The control that opens a long text with no title over it and folds it again. */
export function FoldToggle({ fold: { long, open, turn } }: { fold: TextFold }) {
  const title = open ? 'Fold' : 'Show all';
  return long ? (
    <button type="button" className={cn('rd-toggle', open && 'opened')} aria-expanded={open} aria-label={title} title={title} onClick={() => turn(!open)} data-testid="dashboard.reader.toggle">
      <ChevronDown className="icon" aria-hidden="true" />
    </button>
  ) : null;
}

// ------------------------------------------------------------------ a line

interface OpenedLineProps {
  /** Its key among the conversation's, and the block whose rest is yet to come, none where all of it is there. */
  textKey: string;
  cut?: Place | null;
  className: string;
  title: string;
  line: ReactNode;
  /** The line reads a conversation, its chevron alone opening what is under it. */
  onRead?: () => void;
  testId: string;
  children: ReactNode;
}

/** One muted line that opens to what is under it: by a press, or as the browser's search finds a hit there. */
export function OpenedLine({ textKey, cut = null, className, title, line, onRead, testId, children }: OpenedLineProps) {
  const { open, turn } = useOpened(textKey, cut);
  const found = useFound(() => turn(true));
  const pressed = () => turn(!open);
  const chevron = <ChevronRight className="icon" aria-hidden="true" />;
  return (
    <div ref={found} className={cn(className, open && 'open')} data-testid={testId}>
      {onRead === undefined ? (
        <button type="button" className="rd-row" aria-expanded={open} title={title} onClick={pressed}>
          {chevron}
          {typeof line === 'string' ? <span className="given">{line}</span> : line}
        </button>
      ) : (
        <div className="rd-row">
          <button type="button" className="turn" aria-expanded={open} aria-label={title} title={title} onClick={pressed}>
            {chevron}
          </button>
          <button type="button" className="reads" title="Read the conversation it started" onClick={onRead} data-testid="dashboard.reader.tool.reads">
            {line}
            <TranscriptSign />
          </button>
        </div>
      )}
      <Past open={open}>
        {children}
        {cut !== null && open && <Waits />}
      </Past>
    </div>
  );
}
