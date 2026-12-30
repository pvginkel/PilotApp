/**
 * The page of a browser test, which starts each as the first did: with nothing drawn and nothing kept in
 * the browser, on the suite's window, in the light scheme, its motion reduced. It draws in React's strict
 * mode, and has `css()` beside the locators.
 */

import { beforeEach, vi } from 'vitest';
import { commands, locators, page, utils, type Locator } from 'vitest/browser';
import { cleanup, configure } from 'vitest-browser-react/pure';
import { print } from './faults';
import type {} from './settings.js';

declare module 'vitest/browser' {
  interface LocatorSelectors {
    /** What a CSS selector finds, as Playwright's `locator()`. */
    css: (selector: string) => Locator;
  }
}

/** The window each test starts on, which the settings' `test.browser.viewport` has too. */
const WINDOW = [1280, 720] as const;

// The page's own, before a test could replace it with a stopped one.
const { requestAnimationFrame: atFrame } = window;

/**
 * Vitest's `page.viewport()` answers once the window is asked for, and the page hears of it later: a
 * component drawn in between has the layout of the window before. A page sees its media anew as it draws a
 * frame, and tells what listens to a media query as the next begins.
 */
function awaitTheWindow(): void {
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
}

/**
 * Puts back, before each test of the file, what the one before it can have left: in this page, or in the
 * browser, which a run's files share. `own` puts back what the suite's app has of its own there, once the
 * page is empty and the spies are gone, and before the storage is emptied. The test's own clock is put back
 * at its end (clock.ts). A suite's setup calls it.
 */
export function startAfresh(own: () => void = () => {}): void {
  locators.extend({ css: (selector: string) => selector });
  awaitTheWindow();
  configure({ reactStrictMode: true });

  beforeEach(async ({ onTestFailed }) => {
    // What stood on the page as it failed, which Vitest prints only where a locator is read at once.
    onTestFailed(() => {
      const tree = utils.aria.renderAriaTree(utils.aria.generateAriaTree(document.body));
      const html = utils.prettyDOM(document.body, 5_000, { filterNode: 'svg > *', highlight: false });
      print(`The page as the test failed:\n${tree}\n\n${html}`);
    });
    // The library leaves a test's component standing until the next one draws, where it would write
    // into what is cleared here.
    await cleanup();
    document.body.replaceChildren();
    vi.restoreAllMocks();
    own();
    localStorage.clear();
    sessionStorage.clear();
    // A frame without the focus tells an element that takes it nothing; an app's page has it.
    window.focus();
    getSelection()!.removeAllRanges();
    await commands.freshPage();
    await page.viewport(...WINDOW);
  });
}
