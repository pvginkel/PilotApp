import { cssPx, SizeObserver } from 'pilot-ui';

/**
 * Scrolls the body so that an element drawn in it stands at its top, its scroll margin above it;
 * `start`, a block's own section's start (sections.ts `landingOf`), stands there in its place.
 */
export function scrollToIn(body: HTMLElement, element: HTMLElement, behavior: ScrollBehavior, start: HTMLElement = element) {
  const top =
    cssPx(start.getBoundingClientRect().top - body.getBoundingClientRect().top) -
    body.clientTop +
    body.scrollTop -
    parseFloat(getComputedStyle(element).scrollMarginTop);
  body.scrollTo({ top, behavior });
}

/** The last scroll to a place that was made in each box. */
const lastScrolls = new WeakMap<HTMLElement, () => void>();

/**
 * Whether what stands in the box is laid out as it is seen. Without a width it isn't, though the box can have its
 * height: a timeline whose page was drawn while it was hidden has none as that is shown, until the panel beside it has
 * taken its own in the frame after (use-side-width.ts). A place gone to by then is nowhere near it in the next one.
 */
const hasWidth = (box: HTMLElement) => box.getBoundingClientRect().width !== 0;

/** Calls `then` once the box has a width: at once, or as it gets one, before that is painted. Answers what calls that off. */
function onceWide(box: HTMLElement, then: () => void): () => void {
  if (hasWidth(box)) {
    then();
    return () => {};
  }
  const widened = new SizeObserver(() => {
    if (!hasWidth(box)) return;
    widened.disconnect();
    then();
  });
  widened.observe(box, { box: 'border-box' });
  return () => widened.disconnect();
}

/**
 * Goes to a place in `scroller` by `goTo` once that has a width: at once where it has one, else as the page that
 * is hidden is shown. A text field drawn while the page was hidden takes its text's height only in the frame
 * after that (text-field.tsx), and moves the place: the scroll that `goTo` answers is made there once more,
 * unless the box went to another place meanwhile. Answers what calls it off, but for that second scroll: a
 * landing draws the page anew, and the effect that called for it lets go of it then.
 */
export function goOnceSized(scroller: HTMLElement, goTo: () => (() => void) | undefined): () => void {
  const waits = !hasWidth(scroller);
  return onceWide(scroller, () => {
    const scroll = goTo();
    if (scroll === undefined) return;
    lastScrolls.set(scroller, scroll);
    if (!waits) return;
    requestAnimationFrame(() =>
      beforePaint(scroller, () => {
        if (lastScrolls.get(scroller) === scroll) scroll();
      }),
    );
  });
}

/** Calls `then` once every callback of the frame under way has run, before it is painted: the first call of an observer comes there. */
function beforePaint(scroller: HTMLElement, then: () => void): void {
  const laidOut = new SizeObserver(() => {
    laidOut.disconnect();
    then();
  });
  laidOut.observe(scroller);
}

/** Scrolls `scroller` so that `element` drawn in it stands at its middle, as near as its ends let it. */
export function toMiddle(scroller: HTMLElement, element: Element): void {
  const [box, own] = [scroller.getBoundingClientRect(), element.getBoundingClientRect()];
  scroller.scrollTop += cssPx(own.top + own.height / 2 - box.top) - (scroller.clientTop + scroller.clientHeight / 2);
}
