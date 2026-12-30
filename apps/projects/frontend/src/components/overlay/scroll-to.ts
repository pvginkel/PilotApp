import { cssPx, hasSize, onceSized, SizeObserver } from 'pilot-ui';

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

/**
 * Goes to a place in `scroller` by `goTo` once that has a size: at once where it has one, else as the page that
 * is hidden is shown. A text field drawn while the page was hidden takes its text's height only in the frame
 * after that (text-field.tsx), and moves the place: the scroll that `goTo` answers is made there once more.
 * Answers what calls it off.
 */
export function goOnceSized(scroller: HTMLElement, goTo: () => (() => void) | undefined): () => void {
  const waits = !hasSize(scroller);
  return onceSized(scroller, () => {
    const scroll = goTo();
    if (waits && scroll !== undefined) requestAnimationFrame(() => beforePaint(scroller, scroll));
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
