/**
 * The theme and the size that the page's person picks (look.ts): on the page at once, and kept in the browser
 * in an entry of the page's own (browser-state.ts), beside those of the apps on its origin; what the apps' pages are told
 * of both; and the colour of a browser's own bar, by the page's theme-colors, with the theme's part in it (D194). What a theme and a size make
 * of a page is pilot-ui's page-theme.browser.test.ts's and size.browser.test.tsx's, and what a reload reads
 * tests/look.spec.ts's.
 */

import { cssColour } from 'pilot-ui/testing/colours';
import { expect, onTestFinished, test } from 'vitest';
import { commands, page } from 'vitest/browser';
import { LOOK, SIZE, startLook, THEME } from '@/lib/look';

/** The two as the page's entry has them, beside what else it keeps. */
const kept = () => {
  const { theme, size } = JSON.parse(localStorage.getItem('pilot.shell')!) as Record<string, unknown>;
  return { theme, size };
};
const keep = (saved: unknown) => localStorage.setItem('pilot.shell', JSON.stringify(saved));

/** The page's own theme and zoom. */
const stands = () => [document.documentElement.dataset.theme, document.documentElement.style.getPropertyValue('--zoom')];

test('a theme and a size picked are the page’s at once, and kept', () => {
  expect(stands()).toEqual(['light', '1']);
  THEME.keep('dark');
  expect(stands()).toEqual(['dark', '1']);
  expect(kept()).toEqual({ theme: 'dark', size: null });
  SIZE.keep(4);
  expect(stands()).toEqual(['dark', '1.1']);
  expect(kept()).toEqual({ theme: 'dark', size: 4 });
});

test('a theme chosen in one tab stays when another tab picks a size', () => {
  THEME.keep('light');
  // The other tab's writing, which this page's memory does not have.
  keep({ theme: 'dark', size: null });
  SIZE.keep(0);
  expect(kept()).toEqual({ theme: 'dark', size: 0 });
});

test.each([5, -1, 1.5, '2'])('a size kept as %j is none, nor is a theme that there is not', (size) => {
  keep({ theme: 'sepia', size });
  THEME.keep('dark');
  expect(kept()).toEqual({ theme: 'dark', size: null });
  keep({ theme: 'sepia', size });
  SIZE.keep(2);
  expect(kept()).toEqual({ theme: 'system', size: 2 });
});

test('what an app keeps on the page’s origin is let be', () => {
  const theirs = { pilot: '{"theme":"dark","size":0}', 'pilot.unsent': '{"I12":"Pitch the tent"}' };
  Object.entries(theirs).forEach(([key, value]) => localStorage.setItem(key, value));
  SIZE.keep(3);
  THEME.keep('system');
  expect(kept()).toEqual({ theme: 'system', size: 3 });
  expect(stands()).toEqual(['light', String(32 / 30)]);
  localStorage.removeItem('pilot.shell');
  expect({ ...localStorage }).toEqual(theirs);
});

test('the apps are told of the theme as it is drawn, the system’s too, and of the size as it was picked', async () => {
  const heard = [LOOK.read()];
  onTestFinished(LOOK.onChange(() => heard.push(LOOK.read())));
  expect(heard).toEqual([{ theme: 'light', size: null }]);
  await commands.emulateMedia({ colorScheme: 'dark' });
  await expect.poll(() => heard.at(-1)).toEqual({ theme: 'dark', size: null });
  SIZE.keep(3);
  expect(heard.at(-1)).toEqual({ theme: 'dark', size: 3 });
  THEME.keep('light');
  expect(heard.at(-1)).toEqual({ theme: 'light', size: 3 });
});

const themeColours = () => [...document.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]')];
// As the page is served, which System leaves them at.
const SERVED = themeColours().map(({ content }) => content);

/** The colour the browser paints its own bar in: the first of the page's theme-colors whose media holds. */
const barColour = () => cssColour(themeColours().find(({ media }) => matchMedia(media || 'all').matches)!.content);

test.each(['light', 'dark'] as const)('under a %s system the browser’s bar is served in the tabs’ tint on a phone, and in the top bar’s blue off one', async (scheme) => {
  await commands.emulateMedia({ colorScheme: scheme });
  await expect.poll(() => document.documentElement.dataset.theme).toBe(scheme);
  expect(barColour()).toBe(cssColour('hsl(var(--primary))'));
  await page.viewport(390, 844);
  expect(barColour()).toBe(cssColour('hsl(var(--side))'));
  expect(themeColours().map(({ content }) => content)).toEqual(SERVED);
});

test.each([
  { theme: 'dark', system: 'light' },
  { theme: 'light', system: 'dark' },
] as const)('$theme chosen under a $system system paints a phone’s browser bar in its own tabs’ tint, from the page’s start, and System in the system’s again', async ({ theme, system }) => {
  await page.viewport(390, 844);
  await commands.emulateMedia({ colorScheme: system });
  THEME.keep(theme);
  const tint = cssColour('hsl(var(--side))');
  expect(barColour()).toBe(tint);
  // The page as it is served, and as it starts on that.
  themeColours().forEach((meta, index) => (meta.content = SERVED[index]));
  expect(barColour()).not.toBe(tint);
  startLook();
  expect(barColour()).toBe(tint);

  THEME.keep('system');
  await expect.poll(barColour).toBe(cssColour('hsl(var(--side))'));
  expect(barColour()).not.toBe(tint);
});
