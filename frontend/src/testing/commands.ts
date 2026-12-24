/**
 * What a browser test asks of Playwright's page, which runs beside Vitest and not in the browser:
 * `commands.<name>()` in the test (vitest.config.ts names them, setup.browser.ts types them).
 */

import type { CDPSession } from '@vitest/browser-playwright';
import type { BrowserCommand, BrowserCommandContext } from 'vitest/node';

/** What a page is allowed to use the clipboard by. */
const CLIPBOARD = ['clipboard-read', 'clipboard-write'];

export interface Media {
  colorScheme?: 'light' | 'dark' | null;
  reducedMotion?: 'reduce' | 'no-preference' | null;
}

/** A place in the window, in its pixels. */
export interface Point {
  x: number;
  y: number;
}

/** The page's next two frames: a page sees its media anew as it draws one, and tells what listens to a media query as the next begins. */
const TWO_FRAMES = 'new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))';

/**
 * The media the page reads, as Playwright's `page.emulateMedia()` sets them; null, the browser's own
 * again. It answers once the page has heard of them, the theme that follows the scheme with it.
 */
export const emulateMedia: BrowserCommand<[media: Media]> = async ({ page, frame }, media) => {
  await page.emulateMedia(media);
  await (await frame()).evaluate(TWO_FRAMES);
};

/**
 * The page as each test starts: the light theme, motion reduced, the clipboard open to it, and the
 * mouse's button up and the mouse off the page. Tests of several files share a page, whose mouse
 * stays where the last one left it, over what the next draws.
 */
export const freshPage: BrowserCommand = async (context: BrowserCommandContext) => {
  await context.context.grantPermissions(CLIPBOARD);
  if (onDesktop.delete(context.page)) {
    // The screen is the window again once it has another size: one that stands is not sent anew.
    const { width, height } = context.page.viewportSize()!;
    await context.page.setViewportSize({ width, height: height + 1 });
    await context.page.setViewportSize({ width, height });
  }
  await context.page.mouse.up();
  // Over the page and off it: a tap's hover is let go as the mouse leaves, and by nothing else.
  await context.page.mouse.move(0, 0);
  await context.page.mouse.move(-1, -1);
  // The focus a script gives shows as the keyboard's until a press of the mouse, as on a new page.
  await context.page.keyboard.press('Shift');
  await emulateMedia(context, { colorScheme: 'light', reducedMotion: 'reduce' });
};

/** A session of the browser's protocol for each page, held for as long as the page: what it set goes as it ends. */
const sessions = new WeakMap<BrowserCommandContext['page'], Promise<CDPSession>>();

function sessionOf({ page, context }: BrowserCommandContext): Promise<CDPSession> {
  const session = sessions.get(page) ?? context.newCDPSession(page);
  sessions.set(page, session);
  return session;
}

/** The pages on a desktop's screen. */
const onDesktop = new WeakSet<BrowserCommandContext['page']>();

/** How long a finger that moved rests before it is up, in milliseconds, so that the browser sees it stopped. */
const REST = 100;

/**
 * A finger down at the first place of its way, on through the rest of them, still there for a moment and
 * up. One up on the move has the page run on, and a tap while it runs stops it and clicks nothing. It
 * goes the whole way here, beside the page, so that a test that ends on it leaves no finger down.
 */
export const finger: BrowserCommand<[way: Point[]]> = async (context, [down, ...on]) => {
  const session = await sessionOf(context);
  const touch = (type: 'touchStart' | 'touchMove' | 'touchEnd', ...touchPoints: Point[]) =>
    session.send('Input.dispatchTouchEvent', { type, touchPoints });
  await touch('touchStart', down);
  for (const place of on) await touch('touchMove', place);
  if (on.length > 0) await new Promise((done) => setTimeout(done, REST));
  await touch('touchEnd');
};

/**
 * The window as it is, on a desktop's screen, 1920 by 1080, until `page.viewport()` gives it another
 * size, whose screen is the window again.
 */
export const desktopScreen: BrowserCommand = async (context) => {
  const session = await sessionOf(context);
  const window = context.page.viewportSize()!;
  onDesktop.add(context.page);
  // Another screen first: the session sends no setting it has sent last, though the window has had its own since.
  for (const screenWidth of [1921, 1920]) {
    await session.send('Emulation.setDeviceMetricsOverride', { ...window, screenWidth, screenHeight: 1080, deviceScaleFactor: 1, mobile: false });
  }
  await (await context.frame()).evaluate(TWO_FRAMES);
};

/** Takes the clipboard from the page to the test's end, as a browser does that refuses a copy itself. */
export const refuseClipboard: BrowserCommand = ({ context }) => context.clearPermissions();
