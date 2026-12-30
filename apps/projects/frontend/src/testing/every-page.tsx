/**
 * What holds on every page a test draws on, one with a mouse and one with a touch screen: which windows
 * the app takes for a phone's, what a test finds on its page whatever the one before it left, and what
 * fails a test. Each page's own proof (capabilities.*.test.tsx) declares these beside its own.
 */

import { describe, expect, onTestFinished, test, vi } from 'vitest';
import { commands, page, userEvent } from 'vitest/browser';
import { ReadyBox } from '@/components/shared/ready-box';
import { usePhone } from '@/hooks/use-phone';
import { browserState, rememberInBrowser } from '@/lib/browser-state';
import { startTheme } from '@/lib/theme';
import { boxOf } from 'pilot-ui/testing/boxes';
import { copies } from 'pilot-ui/testing/clipboard';
import { stopClock } from 'pilot-ui/testing/clock';
import { mount } from '@/testing/mount';
import { pickSize } from '@/testing/size';
import { tap } from 'pilot-ui/testing/touch';

export function onEveryPage() {
  describe('A window', windows);
  describe('What a test leaves', leavings);
  describe('A test is failed by', guards);
}

/** The app's query for a phone, by its parts (src/hooks/use-phone.ts). */
const PHONES = ['max-width: 743px', 'max-device-width: 599px', 'max-device-height: 599px'];

/** Every way the app reads the query: the hook, a stylesheet's rule, the `phone:` variant and the page's zoom. */
function Readings() {
  return (
    <>
      <p data-testid="hook">{usePhone() ? 'phone' : 'desk'}</p>
      <div className="prose"><div className="code-block"><pre data-testid="rule">make check</pre></div></div>
      <ReadyBox testId="variant">Start</ReadyBox>
      <div data-testid="length" style={{ width: 100 }} />
    </>
  );
}

function windows() {
  test.each([
    { which: 'of 390 by 844', reads: 'is a phone’s', size: [390, 844], by: ['max-width: 743px', 'max-device-width: 599px'] },
    { which: 'of 844 by 390, a phone on its side,', reads: 'is one by its screen’s height alone', size: [844, 390], by: ['max-device-height: 599px'] },
    { which: 'under 744px wide on a desktop’s screen', reads: 'is one by its width alone', size: [500, 500], desktop: true, by: ['max-width: 743px'] },
    { which: 'under 600px high on a desktop’s screen', reads: 'is none', size: [1280, 500], desktop: true, by: [] },
  ])('$which $reads, to the hook, the stylesheet and the page’s zoom', async ({ size: [width, height], desktop, by }) => {
    const screen = await mount(<Readings />);
    const read = () => ({
      hook: screen.getByTestId('hook').element().textContent,
      rule: getComputedStyle(screen.getByTestId('rule').element()).paddingRight,
      variant: getComputedStyle(screen.getByTestId('variant').element()).flexDirection,
      zoom: document.documentElement.style.getPropertyValue('--zoom'),
      hundred: Math.round(boxOf(screen.getByTestId('length')).width * 10) / 10,
    });
    const desk = { hook: 'desk', rule: '12px', variant: 'row', zoom: '1', hundred: 100 };
    const phone = { hook: 'phone', rule: '36px', variant: 'column', zoom: String(32 / 30), hundred: 106.7 };
    expect(read()).toEqual(desk);

    await page.viewport(width, height);
    if (desktop) await commands.desktopScreen();
    expect([innerWidth, innerHeight]).toEqual([width, height]);
    expect(PHONES.filter((part) => matchMedia(`(${part})`).matches)).toEqual(by);
    await expect.poll(read).toEqual(by.length > 0 ? phone : desk);
  });
}

/** The page as a test finds it. */
const found = () => ({
  window: [innerWidth, innerHeight],
  screen: [screen.width, screen.height],
  zoom: document.documentElement.style.getPropertyValue('--zoom'),
  theme: document.documentElement.dataset.theme,
  still: matchMedia('(prefers-reduced-motion: reduce)').matches,
  remembered: { theme: browserState().theme, size: browserState().size, listWidth: browserState().listWidth },
  stored: localStorage.length,
  focused: document.hasFocus(),
  pointedAt: document.querySelector(':hover'),
  pressed: document.querySelector(':active'),
  selected: getSelection()!.rangeCount,
});
const FRESH: ReturnType<typeof found> = {
  window: [1280, 720],
  screen: [1280, 720],
  zoom: '1',
  theme: 'light',
  still: true,
  remembered: { theme: 'system', size: null, listWidth: 300 },
  stored: 0,
  focused: true,
  pointedAt: null,
  pressed: null,
  selected: 0,
};

function leavings() {
  test('is a phone’s window at a size picked, a theme chosen over the dark one, its motion, a width kept, a stopped clock, a spy, and a button of the mouse held', async () => {
    expect(found()).toEqual(FRESH);
    stopClock('2026-10-20T09:00:00Z');
    copies();
    await commands.refuseClipboard();
    await page.viewport(390, 844);
    await commands.emulateMedia({ colorScheme: 'dark', reducedMotion: 'no-preference' });
    pickSize(4);
    rememberInBrowser({ theme: 'dark', listWidth: 400 });
    startTheme();
    const screen = await mount(<p>Words to select</p>);
    const { x, y } = boxOf(screen.getByText('Words to select'));
    await userEvent.pointer([{ coords: { x: x + 1, y: y + 4 }, keys: '[MouseLeft>]' }, { coords: { x: x + 60, y: y + 4 } }]);
    expect(found()).toMatchObject({ window: [390, 844], zoom: '1.1', theme: 'dark', still: false, stored: 1, selected: 1 });
  });

  test('or a desktop’s screen, and the hover a finger’s tap leaves', async () => {
    expect(found()).toEqual(FRESH);
    await commands.desktopScreen();
    const tapped = await mount(<button type="button" className="btn">Send</button>);
    const { x, y } = boxOf(tapped.getByRole('button'));
    await tap({ x: x + 4, y: y + 4 });
    expect(found()).toMatchObject({ window: [1280, 720], screen: [1920, 1080], pointedAt: document.documentElement });
  });

  test('reaches no test after it, which starts on the page as the first did', async () => {
    expect(found()).toEqual(FRESH);
    expect(new Date().getFullYear()).toBeGreaterThanOrEqual(2026);
    expect(new Date().toISOString()).not.toMatch(/^2026-10-20T09:00/);
    expect(vi.isMockFunction(navigator.clipboard.write)).toBe(false);
    expect((await navigator.permissions.query({ name: 'clipboard-write' as PermissionName })).state).toBe('granted');
  });
}

/** Has a test pass where the setup (setup.browser.ts) failed it, on `words` alone, once its body had passed. */
function failedOn(words: string) {
  onTestFinished(({ task }) => {
    const result = task.result!;
    expect(result.errors?.map(({ message }) => message)).toEqual([words]);
    // Vitest's own `test.fails` takes any failure, and counts apart from the tests that passed.
    Object.assign(result, { state: 'pass', errors: undefined });
  });
}

function guards() {
  test('a request to the API', async () => {
    failedOn('A unit test has no backend, and this one asked it: /api/projects/ui/projects');
    await fetch('/api/projects/ui/projects');
  });

  test('a stream of the API’s', () => {
    failedOn('A unit test has no backend, and this one asked it: /api/projects/ui/sse/stream');
    new EventSource('/api/projects/ui/sse/stream').close();
  });

  test('an image of the API’s', async () => {
    failedOn('A unit test has no backend, and this one asked it: /api/projects/ui/attachments/1');
    const screen = await mount(<img src="/api/projects/ui/attachments/1" alt="A tent" />);
    await expect.poll(() => (screen.getByAltText('A tent').element() as HTMLImageElement).complete).toBe(true);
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
