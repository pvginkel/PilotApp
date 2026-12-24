/**
 * A browser test's page before each of its files: the app's stylesheet, its theme and its size, as
 * `_shell.tsx` starts them, React's strict mode as the app runs under test, and `css()` beside the
 * locators. Each test starts with nothing kept in the browser, on the suite's window, its motion
 * reduced as every Playwright spec's is, and in the light theme. It fails where it asked a backend,
 * where an error reached no one and where the console was given one, and no such error is let pass.
 */

import { afterAll, afterEach, beforeEach, vi } from 'vitest';
import { commands, locators, page, utils, type Locator } from 'vitest/browser';
import { cleanup, configure } from 'vitest-browser-react/pure';
// Before any module of the app's, which reads the storage as it loads.
import '@/testing/empty-storage';
import '@/index.css';
import { browserState, rememberInBrowser } from '@/lib/browser-state';
import { startTheme } from '@/lib/theme';
import { startSize } from '@/lib/zoom';
import type { Media, Point } from '@/testing/commands';
import { nextRun } from '@/testing/own';

declare module 'vitest/browser' {
  interface BrowserCommands {
    desktopScreen: () => Promise<void>;
    emulateMedia: (media: Media) => Promise<void>;
    finger: (way: Point[]) => Promise<void>;
    freshPage: () => Promise<void>;
    refuseClipboard: () => Promise<void>;
  }

  interface LocatorSelectors {
    /** What a CSS selector finds, as Playwright's `locator()`. */
    css: (selector: string) => Locator;
  }
}

// What the page had before a test could replace it: the console's own words, for the setup's, and the
// clock and the frames, for the waits below.
const { error: print } = console;
const { setTimeout: later, requestAnimationFrame: atFrame } = window;

/** What fails the test that runs, each with the stack of where it arose. */
const faults: Error[] = [];

/** A fault told by the setup, whose stack begins at what called `told`. */
function tell(message: string, told: (...args: never[]) => unknown): void {
  const fault = new Error(message);
  Error.captureStackTrace(fault, told);
  faults.push(fault);
}

/** The console's words: a `%s` of the first, as React's warnings have them, is the next one's place. */
function worded([first, ...rest]: unknown[]): string {
  const text = String(first).replace(/%[sdifoO]/g, (place) => (rest.length > 0 ? String(rest.shift()) : place));
  return [text, ...rest.map(String)].join(' ');
}

console.error = function told(...given: unknown[]) {
  // While the page hears of an error no one caught, the words are Vitest's own on it, and the
  // listeners below have the error itself.
  if (window.event?.type === 'error' || window.event?.type === 'unhandledrejection') return;
  tell(`console.error: ${worded(given)}`, told);
};

/** Tells an address of the API's, as the page asks it; the request goes out as it is. */
function asks(url: string, told: (...args: never[]) => unknown): void {
  const { pathname } = new URL(url, location.href);
  if (pathname.startsWith('/api/')) tell(`A unit test has no backend, and this one asked it: ${pathname}`, told);
}

const { fetch: request, EventSource: Stream } = window;
// eslint-disable-next-line no-restricted-syntax -- it tells the call and passes it on
window.fetch = function told(...args: Parameters<typeof fetch>) {
  asks(args[0] instanceof Request ? args[0].url : String(args[0]), told);
  return request(...args);
};
// eslint-disable-next-line no-restricted-syntax -- it tells the call and passes it on
window.EventSource = class Told extends Stream {
  constructor(...args: ConstructorParameters<typeof EventSource>) {
    asks(String(args[0]), Told as never);
    super(...args);
  }
};

// With a listener of a test's own, Vitest leaves an error no one caught to it, where it would else
// end the run red with every test of it green.
window.addEventListener('error', (event) => {
  faults.push(event.error instanceof Error ? event.error : new Error(`Uncaught: ${event.message}`));
});
window.addEventListener('unhandledrejection', ({ reason }) => {
  faults.push(reason instanceof Error ? reason : new Error(`Unhandled rejection: ${String(reason)}`));
});
// An image that did not load, whose event goes no further than its element.
document.addEventListener('error', ({ target }) => target instanceof HTMLImageElement && asks(target.src, asks), { capture: true });

/**
 * Fails on what was told, each its own error in Vitest's report. It waits two turns first: the page
 * tells of a refusal in a turn of its own, after the one that ends the test.
 */
async function failOnFaults(): Promise<void> {
  await new Promise((done) => later(() => later(done)));
  const found = faults.splice(0);
  if (found.length > 0) throw new AggregateError(found);
}

locators.extend({ css: (selector: string) => selector });

// Vitest's answers once the window is asked for, and the page hears of it later: a component drawn in
// between has a phone's layout at the desktop's size (lib/zoom.ts), or the other way round. A page sees
// its media anew as it draws a frame, and tells what listens to a media query as the next begins.
const { viewport } = page;
page.extend({
  async viewport(width, height) {
    await viewport(width, height);
    const frame = () => new Promise((done) => atFrame(done));
    do await frame();
    while (innerWidth !== width || innerHeight !== height);
    await frame();
  },
});
configure({ reactStrictMode: true });
startTheme();
startSize();

/** What the app remembers with nothing kept in the browser. */
const NOTHING_KEPT = browserState();

/**
 * Puts back, before a test, what the one before it can have left: in this page, or in the browser,
 * which a run's files share. The test's own clock is put back at its end (clock.ts).
 */
async function startOver(): Promise<void> {
  nextRun();
  // The library leaves a test's component standing until the next one draws, where it would write
  // into what is cleared here.
  await cleanup();
  document.body.replaceChildren();
  vi.restoreAllMocks();
  const { theme, size } = browserState();
  rememberInBrowser(NOTHING_KEPT);
  localStorage.clear();
  sessionStorage.clear();
  // A theme or a size picked stands on the page until it is started again.
  if (theme !== NOTHING_KEPT.theme) startTheme();
  if (size !== NOTHING_KEPT.size) startSize();
  // A frame without the focus tells an element that takes it nothing; the app's page has it.
  window.focus();
  getSelection()!.removeAllRanges();
  await commands.freshPage();
  await page.viewport(1280, 720);
}

beforeEach(async ({ onTestFailed }) => {
  // What stood on the page as it failed, which Vitest prints only where a locator is read at once.
  onTestFailed(() => {
    const tree = utils.aria.renderAriaTree(utils.aria.generateAriaTree(document.body));
    const html = utils.prettyDOM(document.body, 5_000, { filterNode: 'svg > *', highlight: false });
    print(`The page as the test failed:\n${tree}\n\n${html}`);
  });
  await startOver();
});

afterEach(failOnFaults);

// A fault that came once the file's last test had ended is the file's.
afterAll(failOnFaults);
