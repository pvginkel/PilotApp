/**
 * The theme (F109): system, light or dark, following the OS live under System and holding over it
 * else, kept in the browser; and a phone's browser bar in the tabs' tint of the theme that shows, by
 * the page's theme-colors. What a reload reads of it is theme.spec.ts's.
 */

import { expect, test } from 'vitest';
import { commands, page, userEvent } from 'vitest/browser';
import { THEMES, type Theme } from '@/lib/browser-state';
import { startTheme, useTheme } from '@/lib/theme';
import { cssColour } from 'pilot-ui/testing/colours';
import { mount } from '@/testing/mount';

/** The theme's choice, as the profile menu offers it. */
function Choice() {
  const [theme, choose] = useTheme();
  return (
    <select aria-label="Theme" value={theme} onChange={(event) => choose(event.target.value as Theme)}>
      {THEMES.map((each) => (
        <option key={each}>{each}</option>
      ))}
    </select>
  );
}

/** The choice drawn, on System. */
async function drawn() {
  const choice = (await mount(<Choice />)).getByRole('combobox', { name: 'Theme' });
  return { choice, choose: (theme: Theme) => userEvent.selectOptions(choice, theme) };
}

const shows = (theme: 'light' | 'dark') => expect.poll(() => document.documentElement.dataset.theme).toBe(theme);
const token = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const kept = () => (JSON.parse(localStorage.getItem('pilot')!) as { theme: string }).theme;

/** The colour the browser paints its own bar in: the first of the page's theme-colors whose media holds. */
function barColour(): string {
  const metas = [...document.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]')];
  return cssColour(metas.find(({ media }) => matchMedia(media || 'all').matches)!.content);
}

test('System follows the OS, live', async () => {
  await drawn();
  await shows('light');
  await commands.emulateMedia({ colorScheme: 'dark' });
  await shows('dark');
  await commands.emulateMedia({ colorScheme: 'light' });
  await shows('light');
});

for (const { theme, os, background, secondary } of [
  { theme: 'dark', os: 'light', background: 'rgb(3, 7, 17)', secondary: '215 28% 17%' },
  { theme: 'light', os: 'dark', background: 'rgb(255, 255, 255)', secondary: '220 15% 96%' },
] as const) {
  test(`${theme} holds where the OS is ${os}, over the tokens the OS’s scheme sets too, and System follows the OS again`, async () => {
    const { choice, choose } = await drawn();
    await commands.emulateMedia({ colorScheme: os });
    await shows(os);

    await choose(theme);
    await shows(theme);
    expect(getComputedStyle(document.body).backgroundColor).toBe(background);
    // A token index.css sets in its prefers-color-scheme block.
    expect(token('--secondary')).toBe(secondary);
    expect(kept()).toBe(theme);
    // The OS's scheme changing under it changes nothing.
    await commands.emulateMedia({ colorScheme: theme });
    await commands.emulateMedia({ colorScheme: os });
    await expect.element(choice).toHaveValue(theme);
    expect(document.documentElement.dataset.theme).toBe(theme);

    await choose('system');
    await shows(os);
    expect(kept()).toBe('system');
  });
}

test('a theme chosen over the OS’s paints a phone’s browser bar in its own tabs’ tint, from the app’s start, and System in the OS’s again', async () => {
  await page.viewport(390, 844);
  const { choose } = await drawn();
  const served = [...document.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]')].map((meta) => ({ meta, content: meta.content }));
  const tint = () => cssColour('hsl(var(--side))');

  await choose('dark');
  await shows('dark');
  const dark = tint();
  expect(barColour()).toBe(dark);
  // The page as it is served, and the app starting on it.
  served.forEach(({ meta, content }) => (meta.content = content));
  expect(barColour()).not.toBe(dark);
  startTheme();
  expect(barColour()).toBe(dark);

  await commands.emulateMedia({ colorScheme: 'dark' });
  await choose('light');
  await shows('light');
  const light = tint();
  expect(light).not.toBe(dark);
  expect(barColour()).toBe(light);

  await choose('system');
  await shows('dark');
  expect(barColour()).toBe(dark);
  await commands.emulateMedia({ colorScheme: 'light' });
  await shows('light');
  expect(barColour()).toBe(light);
});
