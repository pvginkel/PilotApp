/**
 * What a browser test asks of Playwright's page, which runs beside Vitest and not in the browser:
 * `commands.<name>()` in the test (vitest.config.ts names them, setup.browser.ts types them).
 */

// Types the context's `page` and `frame`.
import type {} from '@vitest/browser-playwright';
import type { BrowserCommand, BrowserCommandContext } from 'vitest/node';

export interface Media {
  colorScheme?: 'light' | 'dark' | null;
  reducedMotion?: 'reduce' | 'no-preference' | null;
}

/**
 * The media the page reads, as Playwright's `page.emulateMedia()` sets them; null, the browser's own
 * again. It answers once the page has heard of them, the theme that follows the scheme with it: the
 * listeners of a media query run at the page's next frame, before the frame's own callbacks.
 */
export const emulateMedia: BrowserCommand<[media: Media]> = async ({ page, frame }, media) => {
  await page.emulateMedia(media);
  await (await frame()).evaluate('new Promise((done) => requestAnimationFrame(done))');
};

/**
 * The page as each test starts: the light theme, motion reduced, and the mouse off the page. Tests of
 * several files share a page, whose mouse stays where the last one left it, over what the next draws.
 */
export const freshPage: BrowserCommand = async (context: BrowserCommandContext) => {
  await context.page.mouse.move(-1, -1);
  await emulateMedia(context, { colorScheme: 'light', reducedMotion: 'reduce' });
};

/** Whether the page may use the clipboard, which it may at a run's start (vitest.config.ts); without it the browser refuses a copy itself. */
export const allowClipboard: BrowserCommand<[allowed: boolean]> = ({ context }, allowed) =>
  allowed ? context.grantPermissions(['clipboard-read', 'clipboard-write']) : context.clearPermissions();
