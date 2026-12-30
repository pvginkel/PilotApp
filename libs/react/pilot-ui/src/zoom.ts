/**
 * The page's zoom, the size that a person has it at: CSS `zoom` on its root and `--zoom` beside it, so that
 * every length follows it, text, icons, borders and heights alike. Which zoom that is, is the page's to say.
 *
 * Under it the page measures in two units. `getBoundingClientRect`, a pointer's `clientX` and `clientY`,
 * `innerWidth` and `innerHeight`, and the root's `clientWidth` and `clientHeight`, the window's own, are the
 * window's pixels, zoomed; a CSS length, `scrollTop`, `scrollHeight`, any other element's `clientHeight`,
 * `offset*` and a ResizeObserver's sizes are the page's own. A measure written back as a length or a scroll
 * position goes through `cssPx`. A viewport unit is zoomed as any length is, so a length of one divides by
 * `--zoom`.
 */

let zoom = 1;

/** Zooms the page, at once. */
export function zoomPage(to: number): void {
  zoom = to;
  const root = document.documentElement;
  root.style.zoom = String(to);
  root.style.setProperty('--zoom', String(to));
}

/** The page's zoom. */
export const pageZoom = (): number => zoom;

/**
 * A measure in the window's pixels as a length in the page's: to a thousandth of a pixel, so that a
 * whole width measured at a zoom is whole again.
 */
export const cssPx = (px: number): number => Math.round((px / zoom) * 1000) / 1000;
