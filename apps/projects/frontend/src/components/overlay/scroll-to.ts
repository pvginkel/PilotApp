import { cssPx } from '@/lib/zoom';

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

/** Scrolls `scroller` so that `element` drawn in it stands at its middle, as near as its ends let it. */
export function toMiddle(scroller: HTMLElement, element: Element): void {
  const [box, own] = [scroller.getBoundingClientRect(), element.getBoundingClientRect()];
  scroller.scrollTop += cssPx(own.top + own.height / 2 - box.top) - (scroller.clientTop + scroller.clientHeight / 2);
}
