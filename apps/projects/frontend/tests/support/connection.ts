/**
 * The page's connection to the server as a spec breaks it (F149), through the worker's backend:
 * `POST /api/projects/testing/sse/outage` fails every stream connect with a 503 until it ends, and
 * with `silent` keeps the open streams from sending anything, their heartbeat included. The stream of
 * the shell around the page is the worker's Core's, and goes by itself (`dropAround()`). The fixture
 * ends an outage a spec left standing. Beside it, a record of how the page stood, on the page's
 * own clock.
 */

import { expect, type Page } from '@playwright/test';
import { expectConsoleError } from './helpers';
import { getTestEventBuffer } from './helpers/test-events';

export class Outage {
  /** The streams of the worker's Core are down. */
  private around = false;

  constructor(
    private readonly page: Page,
    private readonly backendUrl: string,
    private readonly frontendUrl: string,
  ) {}

  /** The stream drops and stays down, each attempt to open it again failing, until `end()`. */
  async drop(): Promise<void> {
    await this.refuse();
    await this.page.evaluate(() => window.__sseForceReconnect!());
  }

  /** The streams of every shell's page drop and stay down until `end()`, and the app's pages in them keep theirs. */
  async dropAround(): Promise<void> {
    await expectConsoleError(this.page, /503/);
    const response = await this.page.request.post(this.atCore, { data: { silent: false } });
    expect(response.status(), await response.text()).toBe(204);
    this.around = true;
  }

  /** Each attempt to open a stream fails until `end()`, a stream that stands left standing: a page opened meanwhile has none. */
  async refuse(): Promise<void> {
    await this.start(false);
  }

  /** The open stream sends nothing more, as a connection that died without saying so, and each attempt to open another fails, until `end()`. */
  async silence(): Promise<void> {
    await this.start(true);
  }

  async end(): Promise<void> {
    const response = await this.page.request.delete(`${this.backendUrl}/api/projects/testing/sse/outage`);
    expect(response.status(), await response.text()).toBe(204);
    if (!this.around) return;
    const answer = await this.page.request.delete(this.atCore);
    expect(answer.status(), await answer.text()).toBe(204);
    this.around = false;
  }

  private get atCore(): string {
    return new URL('/api/core/testing/sse/outage', this.frontendUrl).href;
  }

  private async start(silent: boolean): Promise<void> {
    // Each attempt that fails is said in the console: the browser's 503, or on the SharedWorker's
    // path the provider's line for the worker's error.
    await expectConsoleError(this.page, /503|SSE connection error/);
    const response = await this.page.request.post(`${this.backendUrl}/api/projects/testing/sse/outage?silent=${silent}`);
    expect(response.status(), await response.text()).toBe(204);
  }
}

/** How the page stood from a moment on: whether its browser was online and its stream stood, and the tint's badge or none. */
interface ConnectionMoment {
  /** The page's `performance.now()`. */
  at: number;
  online: boolean;
  connected: boolean;
  /** The streams the page has opened since the record began, each counted as it is opened; the SharedWorker's are its own. */
  opened: number;
  badge: string | null;
}

type Watched = { connectionMoments: ConnectionMoment[]; lookAtConnection: () => void };

/**
 * Records each change of how the page stands, read by the returned call: the tint as the page
 * draws it, the browser's network and a stream's opening as the page meets them, whether the
 * stream stands every 25 ms and at each read.
 */
export async function watchConnection(page: Page): Promise<() => Promise<ConnectionMoment[]>> {
  await page.evaluate(() => {
    const moments: ConnectionMoment[] = [];
    let opened = 0;
    const look = () => {
      const online = navigator.onLine;
      const connected = window.__deploymentSseControls?.getStatus().isConnected ?? false;
      const badge = document.querySelector('[data-testid="shell.connection.badge"]')?.textContent ?? null;
      const last = moments.at(-1);
      if (last?.online === online && last.connected === connected && last.opened === opened && last.badge === badge) return;
      moments.push({ at: performance.now(), online, connected, opened, badge });
    };
    look();
    window.setInterval(look, 25);
    // Captured, so that the record has the moment before the app acts on it.
    window.addEventListener('offline', look, { capture: true });
    window.addEventListener('online', look, { capture: true });
    window.EventSource = class extends window.EventSource {
      constructor(url: string | URL, init?: EventSourceInit) {
        super(url, init);
        opened += 1;
        look();
      }
    };
    new MutationObserver(look).observe(document.body, { subtree: true, childList: true, characterData: true });
    Object.assign(window, { connectionMoments: moments, lookAtConnection: look });
  });
  return () =>
    page.evaluate(() => {
      const watched = window as unknown as Watched;
      watched.lookAtConnection();
      return watched.connectionMoments;
    });
}

/** The page's clock now. */
export const pageNow = (page: Page): Promise<number> => page.evaluate(() => performance.now());

/**
 * When the page last heard its stream, on the page's clock: the last of the frames its test events
 * tell of. The SharedWorker tells the page of no heartbeat, so its stream can have been heard since.
 */
export async function lastHeard(page: Page): Promise<number> {
  const origin = await page.evaluate(() => performance.timeOrigin);
  const { events } = getTestEventBuffer(page).snapshot(0);
  const frame = events.filter((event) => event.kind === 'sse' && (event.phase === 'open' || event.phase === 'message')).at(-1);
  if (frame === undefined) throw new Error('The page has heard no frame of its stream');
  return Date.parse(frame.timestamp) - origin;
}

/** The first moment from `after` on that `test` holds for, or a failure naming what was recorded. */
export function firstMoment(moments: ConnectionMoment[], after: number, test: (moment: ConnectionMoment) => boolean): ConnectionMoment {
  const moment = moments.find((each) => each.at >= after && test(each));
  if (moment === undefined) throw new Error(`No such moment after ${after}: ${JSON.stringify(moments)}`);
  return moment;
}

/** The test id of the element a press at the middle of the box would land on. */
export async function pressLandsOn(page: Page, box: { x: number; y: number; width: number; height: number }): Promise<string | null> {
  return page.evaluate(
    ([x, y]) => document.elementFromPoint(x, y)?.closest('[data-testid]')?.getAttribute('data-testid') ?? null,
    [box.x + box.width / 2, box.y + box.height / 2],
  );
}
