/**
 * The theme on the app's page (look.ts; F109): one chosen holds over the OS's, over the page's own tokens
 * too, and is kept in the browser. What a reload reads of it is theme.spec.ts's, and how a theme follows the OS
 * pilot-ui's page-theme.browser.test.tsx's.
 */

import { expect, test } from 'vitest';
import { commands, userEvent } from 'vitest/browser';
import { THEMES, useSetting, type Theme } from 'pilot-ui';
import { THEME } from '@/lib/look';
import { mount } from '@/testing/mount';

/** The theme's choice, as the profile menu offers it. */
function Choice() {
  const [theme, choose] = useSetting(THEME);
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
