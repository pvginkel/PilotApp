/**
 * The browser's own bar: the `theme-color`s that the page is served with, and the one the browser paints its bar in,
 * the first whose `media` holds.
 */

import type { Page } from '@playwright/test';

interface ThemeColour {
  /** Empty for one that holds everywhere. */
  media: string;
  content: string;
}

/** The theme-colors of the page as the server sends it, before any script ran, in their order. */
export async function servedThemeColours(page: Page): Promise<ThemeColour[]> {
  const html = await (await page.request.get(new URL('/', page.url()).href)).text();
  return [...html.matchAll(/<meta name="theme-color"[^>]*>/g)].map(([meta]) => ({
    media: /media="([^"]*)"/.exec(meta)?.[1] ?? '',
    content: /content="([^"]*)"/.exec(meta)![1],
  }));
}

/** A colour as the browser computes it, which can go by the page's tokens: `hsl(var(--side))`. */
export function computed(page: Page, colour: string): Promise<string> {
  return page.evaluate((css) => {
    const probe = document.createElement('div');
    probe.style.backgroundColor = css;
    document.body.append(probe);
    const colour = getComputedStyle(probe).backgroundColor;
    probe.remove();
    return colour;
  }, colour);
}

/** The colour the browser paints its bar in, as it computes it: the first of `colours` whose media holds in the page. */
export async function barColour(page: Page, colours: ThemeColour[]): Promise<string> {
  const first = await page.evaluate((named) => named.findIndex(({ media }) => matchMedia(media || 'all').matches), colours);
  return computed(page, colours[first].content);
}
