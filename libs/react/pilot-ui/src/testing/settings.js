/**
 * What the Vitest settings of a suite take: what a browser test asks of Playwright's page, which runs beside
 * Vitest and not in the browser, `commands.<name>()` in the test, and what the clock's library needs of the
 * build. It is JavaScript, typed by settings.d.ts, since the settings run in Node, which loads no TypeScript
 * of a package.
 */

/** @import { BrowserCommandContext } from 'vitest/node' */
/** @import { CDPSession } from '@vitest/browser-playwright' */
/** @import * as Settings from './settings.js' */

/**
 * The page's window, which the suite's settings give a size.
 *
 * @param {BrowserCommandContext} context
 */
const windowOf = ({ page }) => /** @type {NonNullable<ReturnType<typeof page.viewportSize>>} */ (page.viewportSize());

/** What a page is allowed to use the clipboard by. */
const CLIPBOARD = ['clipboard-read', 'clipboard-write'];

/** The page's next two frames: a page sees its media anew as it draws one, and tells what listens to a media query as the next begins. */
const TWO_FRAMES = 'new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))';

/** @type {typeof Settings.commands.emulateMedia} */
const emulateMedia = async ({ page, frame }, media) => {
  await page.emulateMedia(media);
  await (await frame()).evaluate(TWO_FRAMES);
};

/**
 * The pages on a desktop's screen.
 *
 * @type {WeakSet<BrowserCommandContext['page']>}
 */
const onDesktop = new WeakSet();

/** @type {typeof Settings.commands.freshPage} */
const freshPage = async (context) => {
  await context.context.grantPermissions(CLIPBOARD);
  if (onDesktop.delete(context.page)) {
    // The screen is the window again once it has another size: one that stands is not sent anew.
    const { width, height } = windowOf(context);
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

/**
 * A session of the browser's protocol for each page, held for as long as the page: what it set goes as it ends.
 *
 * @type {WeakMap<BrowserCommandContext['page'], Promise<CDPSession>>}
 */
const sessions = new WeakMap();

/** @param {BrowserCommandContext} context */
function sessionOf({ page, context }) {
  const session = sessions.get(page) ?? context.newCDPSession(page);
  sessions.set(page, session);
  return session;
}

/** How long a finger that moved rests before it is up, in milliseconds, so that the browser sees it stopped. */
const REST = 100;

/** @type {typeof Settings.commands.finger} */
const finger = async (context, [down, ...on]) => {
  const session = await sessionOf(context);
  /** @type {(type: 'touchStart' | 'touchMove' | 'touchEnd', ...touchPoints: Settings.Point[]) => Promise<unknown>} */
  const touch = (type, ...touchPoints) => session.send('Input.dispatchTouchEvent', { type, touchPoints });
  await touch('touchStart', down);
  for (const place of on) await touch('touchMove', place);
  if (on.length > 0) await new Promise((done) => setTimeout(done, REST));
  await touch('touchEnd');
};

/** @type {typeof Settings.commands.desktopScreen} */
const desktopScreen = async (context) => {
  const session = await sessionOf(context);
  const window = windowOf(context);
  onDesktop.add(context.page);
  // Another screen first: the session sends no setting it has sent last, though the window has had its own since.
  for (const screenWidth of [1921, 1920]) {
    await session.send('Emulation.setDeviceMetricsOverride', { ...window, screenWidth, screenHeight: 1080, deviceScaleFactor: 1, mobile: false });
  }
  await (await context.frame()).evaluate(TWO_FRAMES);
};

/** @type {typeof Settings.commands.refuseClipboard} */
const refuseClipboard = ({ context }) => context.clearPermissions();

/** @type {typeof Settings.commands.pressAt} */
const pressAt = ({ page }, { x, y }) => page.mouse.click(x, y);

export const commands = { desktopScreen, emulateMedia, finger, freshPage, pressAt, refuseClipboard };

/** @type {typeof Settings.noTimersModule} */
export const noTimersModule = {
  name: 'no-timers-module',
  setup(build) {
    build.onResolve({ filter: /^timers(\/promises)?$/ }, ({ path }) => ({ path, namespace: 'empty' }));
    build.onLoad({ filter: /./, namespace: 'empty' }, () => ({ contents: '' }));
  },
};
