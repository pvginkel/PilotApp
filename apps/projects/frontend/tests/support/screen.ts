/**
 * A page's screen, which tells a phone apart as its window does (pilot-ui's use-phone.ts): a window under
 * 744 px, or a screen under 600 px either way. Headless Chromium's device media features read the
 * screen Playwright emulates, which is the window's: the test runner passes no `screen` of a
 * device's, and `page.setViewportSize` sets the screen to the window. So a window under 600 px
 * high, set either way, reads as a phone's, a phone's on its side as it should; `setDesktopViewport`
 * sets one on a desktop's screen.
 */

import type { Page } from '@playwright/test';

/**
 * A phone's zoom until a step is picked, 107 % (pilot-ui's size.ts): a length of the page's stands
 * this many of the window's pixels, in a box and at a pointer.
 */
export const PHONE_ZOOM = 32 / 30;

/** A desktop's screen, Desktop Chrome's. */
const DESKTOP = { screenWidth: 1920, screenHeight: 1080 };

/**
 * The page's window at `size` on a desktop's screen, `page.viewportSize()` telling it. The window
 * is sized on its own screen first, and a frame drawn before the desktop's comes can draw a
 * phone's layout under 600 px high: a page that holds what that layout would take down, a scroll
 * or an open view, is sized before it is opened, or kept 600 px high or more.
 */
export async function setDesktopViewport(page: Page, size: { width: number; height: number }): Promise<void> {
  // The session stays attached: detached, it would take the screen it set with it.
  const cdp = await page.context().newCDPSession(page);
  await page.setViewportSize(size);
  await cdp.send('Emulation.setDeviceMetricsOverride', { ...size, ...DESKTOP, deviceScaleFactor: 1, mobile: false });
}
