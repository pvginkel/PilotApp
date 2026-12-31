/**
 * The UI's size (PilotAppSpecs design/mockup/README.md, "The UI's size"): the zoom that the page stands at
 * (zoom.ts), in five steps a thirtieth apart, half a pixel on the 15 px body: 97, 100, 103, 107 and 110 %.
 * Until the person picks one, the second off a phone and the fourth on one (use-phone.ts), where the body
 * reads 16 px; a window that crosses the phone's query takes the other.
 */

import { useSyncExternalStore } from 'react';
import { followSetting, type KeptSetting, type Setting } from './setting';
import { isPhone, onPhoneChange, usePhone } from './use-phone';
import { zoomPage } from './zoom';

/** Each step's zoom: 29/30 to 33/30, the second 1. */
export const SIZES: readonly number[] = Array.from({ length: 5 }, (_, step) => (29 + step) / 30);

/** The step a page stands at until the person picks one: 100 % off a phone, 107 % on one. */
const DEFAULT_STEP = 1;
const PHONE_STEP = 3;

const stepOf = (picked: number | null, phone: boolean): number => picked ?? (phone ? PHONE_STEP : DEFAULT_STEP);

/**
 * Sets the size on the page, the step picked, or while there is none the screen's default, and again at each
 * change of it and as a window crosses the phone's query; runs once, before the first render.
 */
export function startSize(size: Setting<number | null>): void {
  const apply = () => zoomPage(SIZES[stepOf(size.read(), isPhone())]);
  apply();
  followSetting(size, apply);
  onPhoneChange(apply);
}

/** The step the page stands at, and the person's pick of one, which zooms the page at once. */
export function useSize(size: KeptSetting<number | null>): [number, (step: number) => void] {
  return [stepOf(useSyncExternalStore(size.onChange, size.read), usePhone()), size.keep];
}
