/**
 * What holds on every page a test draws on, one with a mouse and one with a touch screen: what a test finds
 * on its page whatever the one before it left, and what fails a test. The test of each page declares these
 * beside its own.
 */

import { describe, expect, onTestFinished, test, vi } from 'vitest';
import { commands, page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { boxOf } from '../src/testing/boxes';
import { copies } from '../src/testing/clipboard';
import { stopClock } from '../src/testing/clock';
import { tapOn } from '../src/testing/touch';

export function onEveryPage() {
  describe('What a test leaves', leavings);
  describe('A test is failed by', guards);
}

/** The page as a test finds it. */
const found = () => ({
  window: [innerWidth, innerHeight],
  screen: [screen.width, screen.height],
  dark: matchMedia('(prefers-color-scheme: dark)').matches,
  still: matchMedia('(prefers-reduced-motion: reduce)').matches,
  stored: localStorage.length + sessionStorage.length,
  drawn: document.body.childElementCount,
  focused: document.hasFocus(),
  pointedAt: document.querySelector(':hover'),
  pressed: document.querySelector(':active'),
  selected: getSelection()!.rangeCount,
});
const FRESH: ReturnType<typeof found> = {
  window: [1280, 720],
  screen: [1280, 720],
  dark: false,
  still: true,
  stored: 0,
  drawn: 0,
  focused: true,
  pointedAt: null,
  pressed: null,
  selected: 0,
};

function leavings() {
  test('is a phone’s window, the dark scheme, its motion, what it kept, a stopped clock, a spy, a clipboard refused, and a button of the mouse held', async () => {
    expect(found()).toEqual(FRESH);
    stopClock('2026-10-20T09:00:00Z');
    copies();
    await commands.refuseClipboard();
    await page.viewport(390, 844);
    await commands.emulateMedia({ colorScheme: 'dark', reducedMotion: 'no-preference' });
    localStorage.setItem('theme', 'dark');
    sessionStorage.setItem('tab', 'one');
    const { x, y } = boxOf((await render(<p>Words to select</p>)).getByText('Words to select'));
    await userEvent.pointer([{ coords: { x: x + 1, y: y + 4 }, keys: '[MouseLeft>]' }, { coords: { x: x + 60, y: y + 4 } }]);
    expect(found()).toMatchObject({ window: [390, 844], dark: true, still: false, stored: 2, drawn: 1, selected: 1 });
  });

  test('or a desktop’s screen, and the hover a finger’s tap leaves', async () => {
    expect(found()).toEqual(FRESH);
    await commands.desktopScreen();
    await tapOn((await render(<button type="button">Send</button>)).getByRole('button'));
    expect(found()).toMatchObject({ window: [1280, 720], screen: [1920, 1080], pointedAt: document.documentElement });
  });

  test('reaches no test after it, which starts on the page as the first did', async () => {
    expect(found()).toEqual(FRESH);
    expect(new Date().toISOString()).not.toMatch(/^2026-10-20T09:00/);
    expect(vi.isMockFunction(navigator.clipboard.write)).toBe(false);
    expect((await navigator.permissions.query({ name: 'clipboard-write' as PermissionName })).state).toBe('granted');
  });
}

/** Has a test pass where the page's guard (src/testing/faults.ts) failed it, on `words` alone, once its body had passed. */
function failedOn(words: string) {
  onTestFinished(({ task }) => {
    const result = task.result!;
    expect(result.errors?.map(({ message }) => message)).toEqual([words]);
    // Vitest's own `test.fails` takes any failure, and counts apart from the tests that passed.
    Object.assign(result, { state: 'pass', errors: undefined });
  });
}

function guards() {
  test('a request to an API', async () => {
    failedOn('A unit test has no backend, and this one asked it: /api/tents');
    await fetch('/api/tents');
  });

  test('a stream of an API’s', () => {
    failedOn('A unit test has no backend, and this one asked it: /api/tents/stream');
    new EventSource('/api/tents/stream').close();
  });

  test('an image of an API’s', async () => {
    failedOn('A unit test has no backend, and this one asked it: /api/tents/1');
    const drawn = await render(<img src="/api/tents/1" alt="A tent" />);
    await expect.poll(() => (drawn.getByAltText('A tent').element() as HTMLImageElement).complete).toBe(true);
  });

  test('words on console.error', () => {
    failedOn('console.error: The dome has no pegs');
    console.error('%s has no pegs', 'The dome');
  });

  test('an error no one catches', () => {
    failedOn('No one catches this');
    setTimeout(() => {
      throw new Error('No one catches this');
    });
  });

  test('a refusal no one catches', () => {
    failedOn('No one catches this');
    void Promise.reject(new Error('No one catches this'));
  });
}
