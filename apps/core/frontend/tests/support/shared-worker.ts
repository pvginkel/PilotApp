/**
 * The worker that a browser's tabs share for their one stream, which a production build's page alone has: the dev
 * server's has its stream itself, as one does whose browser knows no such worker.
 */

import type { BrowserContext, Page } from '@playwright/test';

/** Whether the pages of this run have it, and what is said of a test that needs them to. */
export const HAS_SHARED_WORKER = process.env.PLAYWRIGHT_PREVIEW_MODE === 'true';
export const NEEDS_SHARED_WORKER = 'Needs PLAYWRIGHT_PREVIEW_MODE=true: the dev server’s page never takes the worker';

/** Has the pages of the browser go without it from here on. The page's own clock and its requests then have the stream too. */
export const withoutSharedWorker = (context: BrowserContext) => context.addInitScript(() => Reflect.deleteProperty(window, 'SharedWorker'));

/** The addresses of those that run in the page's browser. */
export async function sharedWorkers(page: Page): Promise<string[]> {
  const session = await page.context().newCDPSession(page);
  try {
    const { targetInfos } = await session.send('Target.getTargets');
    return targetInfos.filter(({ type }) => type === 'shared_worker').map(({ url }) => url);
  } finally {
    await session.detach();
  }
}
