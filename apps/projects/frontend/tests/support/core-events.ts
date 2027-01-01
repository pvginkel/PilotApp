/**
 * What a page of the shell's has heard of Core's stream, event by event, for a spec whose subject is that something
 * moved while nothing in sight shows it. The shell comes from a build, whose tabs have the stream from one worker.
 */

import { expect, type Page } from '@playwright/test';
import { topPage } from './framed-page';

interface CoreEvent {
  channel: string;
  name: string;
  data: unknown;
}

type Hears = { coresEvents: CoreEvent[] };

/** Has the page keep what it hears, from its next load on. The returned call waits until it has heard an event of `channel` that `matches`. */
export async function hearCore(page: Page): Promise<(channel: string, matches: (data: unknown) => boolean) => Promise<void>> {
  await page.addInitScript(() => {
    const heard: CoreEvent[] = [];
    (window as unknown as Hears).coresEvents = heard;
    window.SharedWorker = class extends window.SharedWorker {
      constructor(url: string | URL, options?: string | WorkerOptions) {
        super(url, options);
        // Before the page's own listener, and in the same task.
        this.port.addEventListener('message', ({ data }: MessageEvent<{ type: string; event: CoreEvent }>) => {
          if (data.type === 'event') heard.push(data.event);
        });
      }
    };
  });
  return async (channel, matches) => {
    const heard = () => topPage(page).evaluate(() => (window as unknown as Hears).coresEvents);
    await expect.poll(async () => (await heard()).some((event) => event.channel === channel && matches(event.data))).toBe(true);
  };
}
