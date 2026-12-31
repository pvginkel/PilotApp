/**
 * The page's theme (page-theme.ts; F109): system, light or dark, following the system's live under System and
 * holding over it else, from the page's start and at each change of the setting; and what the page has beside
 * the palette told the theme that was chosen.
 */

import { expect, test } from 'vitest';
import { commands } from 'vitest/browser';
import { keptInMemory } from '../tests/kept';
import { startTheme, type Theme } from './page-theme';

const shown = () => document.documentElement.dataset.theme;
const ground = () => getComputedStyle(document.body).backgroundColor;
const [LIGHT, DARK] = ['rgb(255, 255, 255)', 'rgb(3, 7, 17)'];

/** The page started on a theme, after the setup's start on System: what starts last has the last word. */
function started(theme: Theme) {
  const setting = keptInMemory(theme);
  /** Each theme told, and the one that the page had by then. */
  const told: [Theme, string?][] = [];
  startTheme(setting, (chosen) => told.push([chosen, shown()]));
  return { setting, told };
}

test('System follows the system’s, live', async () => {
  started('system');
  expect([shown(), ground()]).toEqual(['light', LIGHT]);
  await commands.emulateMedia({ colorScheme: 'dark' });
  expect([shown(), ground()]).toEqual(['dark', DARK]);
  await commands.emulateMedia({ colorScheme: 'light' });
  expect([shown(), ground()]).toEqual(['light', LIGHT]);
});

test.each([
  { theme: 'dark', system: 'light', drawn: DARK },
  { theme: 'light', system: 'dark', drawn: LIGHT },
] as const)('$theme holds where the system’s is $system, from the start or picked, and System follows it again', async ({ theme, system, drawn }) => {
  await commands.emulateMedia({ colorScheme: system });
  const { setting } = started(theme);
  expect([shown(), ground()]).toEqual([theme, drawn]);
  setting.keep('system');
  expect(shown()).toBe(system);

  setting.keep(theme);
  expect([shown(), ground()]).toEqual([theme, drawn]);
  // The system's changing under it changes nothing.
  await commands.emulateMedia({ colorScheme: theme });
  await commands.emulateMedia({ colorScheme: system });
  expect(shown()).toBe(theme);

  setting.keep('system');
  expect(shown()).toBe(system);
});

test('what the page colours beside the palette hears of the theme chosen, at the start and at each change, once the page has it', async () => {
  const { setting, told } = started('dark');
  expect(told).toEqual([['dark', 'dark']]);
  setting.keep('light');
  setting.keep('system');
  setting.keep('dark');
  expect(told.slice(1)).toEqual([
    ['light', 'light'],
    ['system', 'light'],
    ['dark', 'dark'],
  ]);
});
