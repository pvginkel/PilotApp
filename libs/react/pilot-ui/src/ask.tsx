/**
 * The one question for every act that asks first (F67.1; ui-conventions.md, "One question
 * for every act that asks first"), the mockup's `askOn()`, `placeAskPop()` and `dropAsk()`: a press
 * on the act's button opens a popover under it, centred on it and 9px off it, kept 8px inside the
 * window and over the button where the room under it is short, a triangle on its edge pointing at
 * the button's middle. It holds the act and Cancel and no words, the act's button carrying them in
 * its tooltip; a question in words (`head`) puts its head and its lines over the two, at most
 * 400px wide. The button that asks keeps its hover's look while it asks (`asking`). Cancel has
 * the focus as it opens; Cancel, Esc and a press anywhere outside the popover, that button's own
 * included, drop it, the focus back on that button. While it stands a clear layer lies over the
 * page under it: a press there drops the question and reaches nothing else, the page does not
 * scroll under the wheel or a swipe, and nothing under the pointer shows its hover. A press in the page
 * around this one's frame (page-around.ts), which the layer doesn't reach, drops it too and does there
 * what it does. A button gone, or out of sight, drops it; a page that is hidden whole leaves it standing.
 * The act is a press that writes (F148), in the danger's colour where it stops work and leaves it stopped
 * and the primary's where it starts or pauses work, with Pilot's mark where it starts Pilot's work
 * (F59.3); while its press is on its way, Cancel is disabled and neither Cancel, Esc nor a press outside
 * drops the question, though its button gone or out of sight still does. What the act's landing does to
 * the question is its caller's: an act that takes its button away takes the question with it. So is what
 * a press that drops it does beyond that, Cancel's or one outside it: a menu the question stands
 * under closes with it.
 */

import { useEffect, useLayoutEffect, useRef, type ComponentType, type SVGAttributes, type SyntheticEvent } from 'react';
import { createPortal } from 'react-dom';
import { BusyIcon } from './busy-icon';
import { cn } from './cn';
import { LAYERS, useEscape } from './escape';
import { hasSize } from './measure';
import { onPressAround } from './page-around';
import type { Ask } from './use-ask';
import { cssPx } from './zoom';

interface AskPopProps<T extends HTMLElement> {
  ask: Ask<T>;
  /** The act's words on its button, its icon, and its colour. */
  label: string;
  icon: ComponentType<SVGAttributes<SVGSVGElement>>;
  tone: 'danger' | 'primary';
  /** The act's words in full, its button's tooltip. */
  title: string;
  /** The question in words over the two buttons, and the lines under it. */
  head?: string;
  lines?: readonly string[];
  /** The act starts Pilot's work. */
  starts?: boolean;
  /** The act's press is on its way. */
  pending: boolean;
  /** The act, pressed on its button. */
  onAct: (button: HTMLButtonElement) => void;
  /** Once a press has dropped it, Cancel's or one outside it; Esc's is not a press. */
  onPressAway?: () => void;
  /** The popover's; its act's is `<testId>.yes`, its Cancel's `<testId>.cancel` and the layer's `<testId>.layer`. */
  testId: string;
}

/** The question, while `ask` has it open. */
export function AskPop<T extends HTMLElement>(props: AskPopProps<T>) {
  return props.ask.open ? <Question {...props} /> : null;
}

/** The popover's distance from its button, the least it keeps from the window's edge, and the least its pointer keeps from its corners, in pixels. */
const GAP = 9;
const EDGE = 8;
const CORNER = 12;

// The popover stands in the page's body, outside every pane that could cut it; a press in it, or on
// the layer, reaches nothing the button that asks stands in.
const kept = (event: SyntheticEvent) => event.stopPropagation();
const KEPT = {
  onClick: kept,
  onAuxClick: kept,
  onDoubleClick: kept,
  onContextMenu: kept,
  onPointerDown: kept,
  onPointerUp: kept,
  onMouseDown: kept,
  onMouseUp: kept,
  onTouchStart: kept,
  onTouchEnd: kept,
  onKeyUp: kept,
};

function Question<T extends HTMLElement>({
  ask,
  label,
  icon: Icon,
  tone,
  title,
  head,
  lines = [],
  starts = false,
  pending,
  onAct,
  onPressAway,
  testId,
}: AskPopProps<T>) {
  const { button, drop, close } = ask;
  const pop = useRef<HTMLDivElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const waits = useRef(pending);
  useLayoutEffect(() => {
    waits.current = pending;
  });
  const dismiss = () => {
    if (!waits.current) drop();
  };
  const pressAway = () => {
    if (waits.current) return;
    drop();
    onPressAway?.();
  };
  useEscape(LAYERS.menu, true, dismiss);
  const away = useRef(pressAway);
  useLayoutEffect(() => {
    away.current = pressAway;
  });
  useEffect(() => onPressAround(() => away.current()), []);

  useLayoutEffect(() => {
    place(pop.current!, button!);
    cancel.current!.focus({ preventScroll: true });
  }, [button]);

  // It follows its button wherever the page moves it, and goes where the button goes or leaves the
  // sight; meanwhile the page holds still under the wheel and a swipe.
  useEffect(() => {
    const own = pop.current!;
    let frame = 0;
    let last = '';
    const follow = () => {
      if (button === null || !button.isConnected) return close();
      // The question's own size tells of the whole page hidden, in which it stands as it was; its button's
      // tells of what the button stands in gone from sight alone.
      if (hasSize(own)) {
        const box = button.getBoundingClientRect();
        const now = [box.left, box.top, box.width, box.height, own.offsetWidth, own.offsetHeight, window.innerWidth, window.innerHeight].join();
        if (now !== last) {
          if (outOfSight(button)) return close();
          last = now;
          place(own, button);
        }
      }
      frame = requestAnimationFrame(follow);
    };
    frame = requestAnimationFrame(follow);
    const still = (event: Event) => event.preventDefault();
    window.addEventListener('wheel', still, { passive: false });
    window.addEventListener('touchmove', still, { passive: false });
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener('wheel', still);
      window.removeEventListener('touchmove', still);
    };
  }, [button, close]);

  const buttons = (
    <>
      <button
        type="button"
        className={cn('btn btn-sm', tone === 'danger' ? 'btn-danger' : 'btn-primary')}
        disabled={pending}
        title={title}
        onClick={(event) => onAct(event.currentTarget)}
        data-testid={`${testId}.yes`}
      >
        <BusyIcon busy={pending} starts={starts}>
          <Icon className="icon" aria-hidden="true" />
        </BusyIcon>
        {label}
      </button>
      <button ref={cancel} type="button" className="btn btn-sm" disabled={pending} onClick={pressAway} data-testid={`${testId}.cancel`}>
        Cancel
      </button>
    </>
  );

  return createPortal(
    <div
      className="ask"
      {...KEPT}
      // The page's keys are not the question's: Esc drops it here, as the page's would.
      onKeyDown={(event) => {
        event.stopPropagation();
        if (event.key !== 'Escape') return;
        event.preventDefault();
        dismiss();
      }}
    >
      <div className="ask-layer" onClick={pressAway} data-testid={`${testId}.layer`} />
      <div ref={pop} className={cn('ask-pop', head !== undefined && 'worded')} role="dialog" aria-label={label} data-testid={testId}>
        {head !== undefined && (
          <div className="ask-words">
            <p className="ask-head" data-testid={`${testId}.head`}>
              {head}
            </p>
            {lines.map((line, index) => (
              <p key={index} data-testid={`${testId}.line`}>
                {line}
              </p>
            ))}
          </div>
        )}
        {head === undefined ? buttons : <div className="ask-buttons">{buttons}</div>}
      </div>
    </div>,
    document.body,
  );
}

/**
 * The popover under its button and centred on it, kept inside the window, over the button where
 * the room under it is short; its pointer at the button's middle, kept inside its corners.
 */
function place(pop: HTMLElement, anchor: HTMLElement): void {
  // The button measured in the window's pixels, placed in the page's.
  const box = anchor.getBoundingClientRect();
  const [top, bottom] = [cssPx(box.top), cssPx(box.bottom)];
  const [width, height] = [cssPx(document.documentElement.clientWidth), cssPx(document.documentElement.clientHeight)];
  const below = bottom + GAP + pop.offsetHeight <= height - EDGE;
  const middle = cssPx(box.left + box.width / 2);
  const left = Math.max(EDGE, Math.min(width - pop.offsetWidth - EDGE, middle - pop.offsetWidth / 2));
  pop.style.left = `${left}px`;
  pop.style.top = `${below ? bottom + GAP : top - GAP - pop.offsetHeight}px`;
  pop.style.setProperty('--arrow-x', `${Math.max(CORNER, Math.min(pop.offsetWidth - CORNER, middle - left))}px`);
  pop.classList.toggle('above', !below);
}

/** A button out of sight: outside the window, or scrolled out of a pane that cuts it. */
function outOfSight(element: HTMLElement): boolean {
  const box = element.getBoundingClientRect();
  if (box.width === 0 || box.right <= 0 || box.left >= window.innerWidth || box.bottom <= 0 || box.top >= window.innerHeight) return true;
  for (let pane = element.parentElement; pane !== null && pane !== document.body; pane = pane.parentElement) {
    const { overflowX, overflowY } = getComputedStyle(pane);
    if (overflowX === 'visible' && overflowY === 'visible') continue;
    const cut = pane.getBoundingClientRect();
    if (box.bottom <= cut.top || box.top >= cut.bottom || box.right <= cut.left || box.left >= cut.right) return true;
  }
  return false;
}
