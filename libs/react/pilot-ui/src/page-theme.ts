/**
 * The page's theme: the system's, light or dark. Its `data-theme` is what the palette goes by (palette.css), and
 * under `system` it follows the system's, live.
 */

import { followSetting, type Setting } from './setting';

export const THEMES = ['system', 'light', 'dark'] as const;
export type Theme = (typeof THEMES)[number];

/**
 * Sets the theme on the page, and again at each change of it or of the system's; runs once, before the first
 * render. `colour` gives what the page has beside the palette its colour, as a phone's browser bar.
 */
export function startTheme(theme: Setting<Theme>, colour: (theme: Theme) => void = () => {}): void {
  const systemDark = window.matchMedia('(prefers-color-scheme: dark)');
  const apply = () => {
    const chosen = theme.read();
    const dark = chosen === 'dark' || (chosen === 'system' && systemDark.matches);
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    colour(chosen);
  };
  apply();
  followSetting(theme, apply);
  systemDark.addEventListener('change', apply);
}
