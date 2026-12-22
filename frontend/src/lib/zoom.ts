/**
 * The UI's size (PilotAppSpecs design/mockup/README.md, "The UI's size"): a zoom on the page's
 * root, `--zoom` beside it, so that every length follows it, text, icons, borders and heights
 * alike. Five steps a thirtieth apart, half a pixel on the 15 px body: 97, 100, 103, 107 and
 * 110 %. Until the person picks one, the second; the pick is kept in the browser.
 *
 * A viewport unit is zoomed as any length is, so a length of one divides by `--zoom`, and the
 * app's frame is `h-window` (app-theme.css).
 */

import { browserState, rememberInBrowser, SIZE_STEPS, useBrowserState } from '@/lib/browser-state';

/** Each step's zoom: 29/30 to 33/30, the second 1. */
export const SIZES: readonly number[] = Array.from({ length: SIZE_STEPS }, (_, step) => (29 + step) / 30);

/** The step a browser stands at until the person picks one. */
const DEFAULT_STEP = 1;

const stepOf = (chosen: number | null): number => chosen ?? DEFAULT_STEP;

function applySize(step: number): void {
  const zoom = String(SIZES[step]);
  const root = document.documentElement;
  root.style.zoom = zoom;
  root.style.setProperty('--zoom', zoom);
}

/** Sets the kept size on the page, the default while none is picked; runs once, before the first render. */
export function startSize(): void {
  applySize(stepOf(browserState().size));
}

/** The person's pick of a step, kept in the browser, which zooms the page at once. */
function pick(step: number): void {
  rememberInBrowser({ size: step });
  applySize(step);
}

/** The step the page stands at, and the person's pick of one. */
export function useSize(): [number, (step: number) => void] {
  return [stepOf(useBrowserState().size), pick];
}
