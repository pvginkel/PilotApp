// What the page and the protocol's session of a test are, by Playwright's types.
import type {} from '@vitest/browser-playwright';
import type { DepOptimizationOptions } from 'vite';
import type { BrowserCommand } from 'vitest/node';

export interface Media {
  colorScheme?: 'light' | 'dark' | null;
  reducedMotion?: 'reduce' | 'no-preference' | null;
}

/** A place in the window, in its pixels. */
export interface Point {
  x: number;
  y: number;
}

/** What a browser test asks of Playwright's page, for `test.browser.commands`. */
export const commands: {
  /**
   * The window as it is, on a desktop's screen, 1920 by 1080, until `page.viewport()` gives it another
   * size, whose screen is the window again.
   */
  desktopScreen: BrowserCommand;
  /**
   * The media the page reads, as Playwright's `page.emulateMedia()` sets them; null, the browser's own
   * again. It answers once the page has heard of them, a theme that follows the scheme with it.
   */
  emulateMedia: BrowserCommand<[media: Media]>;
  /**
   * A finger down at the first place of its way, on through the rest of them, still there for a moment and
   * up. One up on the move has the page run on, and a tap while it runs stops it and clicks nothing. It
   * goes the whole way here, beside the page, so that a test that ends on it leaves no finger down.
   */
  finger: BrowserCommand<[way: Point[]]>;
  /**
   * The page as each test starts: the light scheme, motion reduced, the clipboard open to it, and the
   * mouse's button up and the mouse off the page. Tests of several files share a page, whose mouse
   * stays where the last one left it, over what the next draws.
   */
  freshPage: BrowserCommand;
  /** The mouse pressed at a place in the window, whichever page stands there: the one around the test's own, which no locator reaches, too. */
  pressAt: BrowserCommand<[at: Point]>;
  /** Takes the clipboard from the page to the test's end, as a browser does that refuses a copy itself. */
  refuseClipboard: BrowserCommand;
};

/**
 * Gives a page Node's `timers` as a module with nothing in it, which the clock's library (clock.ts) asks
 * for: Vite's own stand-in for a module of Node's writes a warning into the run at each look of the
 * library's at it. It is for `optimizeDeps.esbuildOptions.plugins`, where the page's packages are bundled.
 */
export const noTimersModule: NonNullable<NonNullable<DepOptimizationOptions['esbuildOptions']>['plugins']>[number];

declare module 'vitest/browser' {
  interface BrowserCommands {
    desktopScreen: () => Promise<void>;
    emulateMedia: (media: Media) => Promise<void>;
    finger: (way: Point[]) => Promise<void>;
    freshPage: () => Promise<void>;
    pressAt: (at: Point) => Promise<void>;
    refuseClipboard: () => Promise<void>;
  }
}
