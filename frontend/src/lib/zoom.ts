/**
 * The UI's size (PilotAppSpecs design/mockup/README.md, "The UI's size"): a zoom on the page's
 * root, `--zoom` beside it, so that every length follows it, text, icons, borders and heights
 * alike. Five steps a thirtieth apart, half a pixel on the 15 px body: 97, 100, 103, 107 and
 * 110 %. Until the person picks one, the second off a phone and the fourth on one (use-phone.ts),
 * where the body reads 16 px; a window that crosses the phone's query takes the other. The pick is
 * kept in the browser.
 *
 * Under the zoom the page measures in two units. `getBoundingClientRect`, a pointer's `clientX` and
 * `clientY`, `innerWidth` and `innerHeight`, and the root's `clientWidth` and `clientHeight`, the
 * window's own, are the window's pixels, zoomed; a CSS length, `scrollTop`, `scrollHeight`, any other
 * element's `clientHeight`, `offset*` and a ResizeObserver's sizes are the page's own. A measure written back as a length or a scroll position goes through `cssPx`. A viewport
 * unit is zoomed as any length is, so a length of one divides by `--zoom`, and the app's frame is
 * `h-window` (app-theme.css).
 */

import { isPhone, onPhoneChange, usePhone } from '@/hooks/use-phone';
import { browserState, rememberInBrowser, SIZE_STEPS, useBrowserState } from '@/lib/browser-state';

/** Each step's zoom: 29/30 to 33/30, the second 1. */
export const SIZES: readonly number[] = Array.from({ length: SIZE_STEPS }, (_, step) => (29 + step) / 30);

/** The step a browser stands at until the person picks one: 100 % off a phone, 107 % on one. */
const DEFAULT_STEP = 1;
const PHONE_STEP = 3;

const stepOf = (chosen: number | null, phone: boolean): number => chosen ?? (phone ? PHONE_STEP : DEFAULT_STEP);

let zoom = 1;

/** The page's zoom. */
export const pageZoom = (): number => zoom;

/**
 * A measure in the window's pixels as a length in the page's: to a thousandth of a pixel, so that a
 * whole width measured at a zoom is whole again.
 */
export const cssPx = (px: number): number => Math.round((px / zoom) * 1000) / 1000;

function applySize(step: number): void {
  zoom = SIZES[step];
  const root = document.documentElement;
  root.style.zoom = String(zoom);
  root.style.setProperty('--zoom', String(zoom));
}

/**
 * Sets the kept size on the page, the screen's default while none is picked, and again as a window
 * crosses the phone's query; runs once, before the first render.
 */
export function startSize(): void {
  const apply = () => applySize(stepOf(browserState().size, isPhone()));
  apply();
  onPhoneChange(apply);
}

/** The person's pick of a step, kept in the browser, which zooms the page at once. */
function pick(step: number): void {
  applySize(step);
  rememberInBrowser({ size: step });
}

/** The step the page stands at, and the person's pick of one. */
export function useSize(): [number, (step: number) => void] {
  return [stepOf(useBrowserState().size, usePhone()), pick];
}
