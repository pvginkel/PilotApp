/**
 * The UI's size (PilotAppSpecs design/mockup/README.md, "The UI's size"): the zoom that the page stands at
 * (pilot-ui's zoom.ts), in five steps a thirtieth apart, half a pixel on the 15 px body: 97, 100, 103, 107
 * and 110 %. Until the person picks one, the second off a phone and the fourth on one (use-phone.ts), where
 * the body reads 16 px; a window that crosses the phone's query takes the other. The pick is kept in the
 * browser. The app's frame is `h-window` (app-theme.css), the window's height at any of them.
 */

import { zoomPage } from 'pilot-ui';
import { isPhone, onPhoneChange, usePhone } from '@/hooks/use-phone';
import { browserState, rememberInBrowser, SIZE_STEPS, useBrowserState } from '@/lib/browser-state';

/** Each step's zoom: 29/30 to 33/30, the second 1. */
export const SIZES: readonly number[] = Array.from({ length: SIZE_STEPS }, (_, step) => (29 + step) / 30);

/** The step a browser stands at until the person picks one: 100 % off a phone, 107 % on one. */
const DEFAULT_STEP = 1;
const PHONE_STEP = 3;

const stepOf = (chosen: number | null, phone: boolean): number => chosen ?? (phone ? PHONE_STEP : DEFAULT_STEP);

/**
 * Sets the kept size on the page, the screen's default while none is picked, and again as a window
 * crosses the phone's query; runs once, before the first render.
 */
export function startSize(): void {
  const apply = () => zoomPage(SIZES[stepOf(browserState().size, isPhone())]);
  apply();
  onPhoneChange(apply);
}

/** The person's pick of a step, kept in the browser, which zooms the page at once. */
function pick(step: number): void {
  zoomPage(SIZES[step]);
  rememberInBrowser({ size: step });
}

/** The step the page stands at, and the person's pick of one. */
export function useSize(): [number, (step: number) => void] {
  return [stepOf(useBrowserState().size, usePhone()), pick];
}
