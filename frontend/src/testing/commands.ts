/**
 * What a browser test asks of Playwright's page, which runs beside Vitest and not in the browser:
 * `commands.<name>()` in the test (vitest.config.ts names them, setup.browser.ts types them).
 */

// Types the context's `page` and `frame`.
import type {} from '@vitest/browser-playwright';
import type { BrowserCommand, BrowserCommandContext } from 'vitest/node';

/** What a page is allowed to use the clipboard by. */
const CLIPBOARD = ['clipboard-read', 'clipboard-write'];

export interface Media {
  colorScheme?: 'light' | 'dark' | null;
  reducedMotion?: 'reduce' | 'no-preference' | null;
}

/**
 * The media the page reads, as Playwright's `page.emulateMedia()` sets them; null, the browser's own
 * again. It answers once the page has heard of them, the theme that follows the scheme with it: a page
 * sees its media anew as it draws a frame, and tells what listens to a media query as the next begins.
 */
export const emulateMedia: BrowserCommand<[media: Media]> = async ({ page, frame }, media) => {
  await page.emulateMedia(media);
  await (await frame()).evaluate('new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))');
};

/**
 * The page as each test starts: the light theme, motion reduced, the clipboard open to it, and the
 * mouse's button up and the mouse off the page. Tests of several files share a page, whose mouse
 * stays where the last one left it, over what the next draws.
 */
export const freshPage: BrowserCommand = async (context: BrowserCommandContext) => {
  await context.context.grantPermissions(CLIPBOARD);
  await context.page.mouse.up();
  // Over the page and off it: a tap's hover is let go as the mouse leaves, and by nothing else.
  await context.page.mouse.move(0, 0);
  await context.page.mouse.move(-1, -1);
  // The focus a script gives shows as the keyboard's until a press of the mouse, as on a new page.
  await context.page.keyboard.press('Shift');
  await emulateMedia(context, { colorScheme: 'light', reducedMotion: 'reduce' });
};

/** Takes the clipboard from the page to the test's end, as a browser does that refuses a copy itself. */
export const refuseClipboard: BrowserCommand = ({ context }) => context.clearPermissions();
