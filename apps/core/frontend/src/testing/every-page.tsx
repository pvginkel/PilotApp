/**
 * What holds on every page a test draws on, one with a mouse and one with a touch screen: what a test finds on
 * its page whatever the one before it left, and what fails a test. Each page's own proof
 * (capabilities.*.test.tsx) declares these beside its own. What the tools do by themselves is pilot-ui's suite's.
 */

import { describe, expect, onTestFinished, test } from 'vitest';
import { commands, page } from 'vitest/browser';
import { SIZE, THEME } from '@/lib/look';

/** The page as a test finds it. */
const found = () => ({
  window: [innerWidth, innerHeight],
  zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  zoom: document.documentElement.style.getPropertyValue('--zoom'),
  theme: document.documentElement.dataset.theme,
  still: matchMedia('(prefers-reduced-motion: reduce)').matches,
  picked: { theme: THEME.read(), size: SIZE.read() },
  stored: localStorage.length,
});
const FRESH: ReturnType<typeof found> = {
  window: [1280, 720],
  zone: 'Europe/Amsterdam',
  zoom: '1',
  theme: 'light',
  still: true,
  picked: { theme: 'system', size: null },
  stored: 0,
};

/** Has a test pass where the setup (setup.browser.ts) failed it, on `words` alone, once its body had passed. */
function failedOn(words: string) {
  onTestFinished(({ task }) => {
    const result = task.result!;
    expect(result.errors?.map(({ message }) => message)).toEqual([words]);
    // Vitest's own `test.fails` takes any failure, and counts apart from the tests that passed.
    Object.assign(result, { state: 'pass', errors: undefined });
  });
}

export function onEveryPage() {
  describe('What a test leaves', () => {
    test('is a phone’s window at a size picked, a theme chosen over the dark one and its motion', async () => {
      expect(found()).toEqual(FRESH);
      await page.viewport(390, 844);
      await commands.emulateMedia({ colorScheme: 'dark', reducedMotion: 'no-preference' });
      expect(found()).toMatchObject({ zoom: String(32 / 30), theme: 'dark' });
      SIZE.keep(4);
      THEME.keep('light');
      expect(found()).toEqual({ ...FRESH, window: [390, 844], zoom: '1.1', still: false, picked: { theme: 'light', size: 4 }, stored: 1 });
    });

    test('reaches no test after it, which starts on the page as the first did', () => {
      expect(found()).toEqual(FRESH);
    });
  });

  describe('A test is failed by', () => {
    test('a request to the API, which no backend answers', async () => {
      failedOn('A unit test has no backend, and this one asked it: /api/core/ui/auth/self');
      expect((await fetch('/api/core/ui/auth/self')).status).toBe(501);
    });

    test('words on console.error', () => {
      failedOn('console.error: The dome has no pegs');
      console.error('%s has no pegs', 'The dome');
    });
  });
}
