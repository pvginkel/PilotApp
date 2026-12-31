/**
 * How the person has the page: its theme (F109) and the UI's size, both the library's to set on it (pilot-ui's
 * page-theme.ts and size.ts) and kept in the browser (browser-state.ts).
 */

import { told, type Look, type Told } from 'pilot-core-frame';
import { startSize, startTheme, type Theme } from 'pilot-ui';
import { keptSetting } from '@/lib/browser-state';

export const THEME = keptSetting('theme');
export const SIZE = keptSetting('size');

/**
 * A phone's two `theme-color`s in `index.html`, the bottom tabs' tint in each scheme. The browser
 * paints its own bar in the first whose `media` holds: the dark one's under a dark OS, else the
 * light one's.
 */
const bar = {
  dark: document.querySelector<HTMLMetaElement>('meta[name="theme-color"][data-scheme="dark"]')!,
  light: document.querySelector<HTMLMetaElement>('meta[name="theme-color"][data-scheme="light"]')!,
};
const tint = { dark: bar.dark.content, light: bar.light.content };

/** A theme chosen over the OS's gives both its own tint, so that the OS's scheme picks it either way. */
function tintBar(theme: Theme): void {
  bar.dark.content = tint[theme === 'light' ? 'light' : 'dark'];
  bar.light.content = tint[theme === 'dark' ? 'dark' : 'light'];
}

const looks = (): Look => ({ theme: document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light', size: SIZE.read() });

const { tell, ...look } = told(looks());

/** How the page looks, for the apps in their frames: the theme that it is drawn in, the system's too, and the size picked. */
export const LOOK: Told<Look> = look;

/** Sets the theme and the size on the page, which follows both from there; runs once, before the first render. */
export function startLook(): void {
  startTheme(THEME, (theme) => {
    tintBar(theme);
    tell(looks());
  });
  startSize(SIZE);
  SIZE.onChange(() => tell(looks()));
}
