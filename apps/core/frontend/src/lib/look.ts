/**
 * How the person has the page: its theme (F109) and the UI's size, both the library's to set on it (pilot-ui's
 * page-theme.ts and size.ts) and kept in the browser (browser-state.ts).
 */

import { startSize, startTheme } from 'pilot-ui';
import { keptSetting } from '@/lib/browser-state';

export const THEME = keptSetting('theme');
export const SIZE = keptSetting('size');

/** Sets the theme and the size on the page, which follows both from there; runs once, before the first render. */
export function startLook(): void {
  startTheme(THEME);
  startSize(SIZE);
}
