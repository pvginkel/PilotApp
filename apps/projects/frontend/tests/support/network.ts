/**
 * The browser's network as a spec slows it, to see what the page shows while a write is on its way, or
 * holds a part of it, and the page's fetches under way, as the browser reports them.
 */

import type { Page, Request } from '@playwright/test';
import { apiPath } from './api-routes';
import { topPage } from './framed-page';

/** Every request the page sends waits `latency` milliseconds longer, until the returned call. */
export async function slowNetwork(page: Page, latency: number): Promise<() => Promise<void>> {
  const cdp = await page.context().newCDPSession(page);
  const conditions = (wait: number) =>
    cdp.send('Network.emulateNetworkConditions', { offline: false, latency: wait, downloadThroughput: -1, uploadThroughput: -1 });
  await cdp.send('Network.enable');
  await conditions(latency);
  return async () => {
    await conditions(0);
    await cdp.detach();
  };
}

/** Longer than any test takes. */
const PAST_THE_TEST = 600_000;

/**
 * The answers to the page's requests to `path`, an address of the API's, are held in the browser until the
 * returned call, which lands them at once; every other request passes meanwhile. With `search`, those alone
 * whose query it is. In both `*` stands for any text, as in a URL pattern (https://urlpattern.spec.whatwg.org/).
 * The server is asked and answers as ever. For a spec that has to see one answer come and the next not yet: no
 * delay is there to beat, however busy the host.
 */
export async function holdAnswers(page: Page, path: string, search?: string): Promise<() => Promise<void>> {
  const urlPattern = `*://*:*${apiPath(path)}${search === undefined ? '' : `\\?${search}`}`;
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Network.enable');
  await cdp.send('Network.emulateNetworkConditionsByRule', {
    offline: false,
    matchedNetworkConditions: [{ urlPattern, latency: PAST_THE_TEST, downloadThroughput: -1, uploadThroughput: -1 }],
  });
  return async () => {
    await cdp.send('Network.emulateNetworkConditionsByRule', { offline: false, matchedNetworkConditions: [] });
    await cdp.detach();
  };
}

/**
 * Each of the page's requests to an address that begins with `path` fails, as where the server behind it is away, until the
 * returned call; every other request passes meanwhile.
 */
export async function noServer(page: Page, path: string): Promise<() => Promise<void>> {
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Network.enable');
  await cdp.send('Network.setBlockedURLs', { urlPatterns: [{ urlPattern: `*://*:*${path}*`, block: true }] });
  return async () => {
    await cdp.send('Network.setBlockedURLs', { urlPatterns: [] });
    await cdp.detach();
  };
}

/**
 * How long past its response a fetch goes with no end reported before it counts as ended: Chromium
 * can report `requestfinished` or `requestfailed` for a fetch whose response has come tens of seconds
 * late, or not within the test's time, a fetch the page aborted with its body unread among them.
 */
const DROPPED_AFTER = 10_000;

/**
 * The page's fetches under way since the tracker was made, each from its `request` to its
 * `requestfinished` or `requestfailed`, or to DROPPED_AFTER past its response. A stream
 * (`EventSource`) is no fetch.
 */
export class PageFetches {
  private readonly underWay = new Set<Request>();

  constructor(private readonly page: Page) {
    page.on('request', (request) => {
      if (request.resourceType() === 'fetch') this.underWay.add(request);
    });
    const ended = (request: Request) => this.underWay.delete(request);
    page.on('requestfinished', ended);
    page.on('requestfailed', ended);
  }

  /** Every fetch the page had sent before the call has ended. */
  async landed(): Promise<void> {
    // The page reports each fetch it sends before it answers a later evaluate.
    await topPage(this.page).evaluate(() => undefined);
    await Promise.all([...this.underWay].map((request) => this.ended(request)));
  }

  private async ended(request: Request): Promise<void> {
    const response = await request.response();
    if (response === null) return;
    let dropped: ReturnType<typeof setTimeout> | undefined;
    await Promise.race([response.finished(), new Promise((resolve) => (dropped = setTimeout(resolve, DROPPED_AFTER)))]);
    clearTimeout(dropped);
    this.underWay.delete(request);
  }
}
