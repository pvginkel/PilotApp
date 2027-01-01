/**
 * Whether the app's page hears its server now, by the channels that its parts follow (`src/lib/channels.ts`), for a spec
 * whose subject is what a page does at an event, or that counts what it reads. What came before is in what the page reads again
 * as it begins to hear.
 */

import type { Page } from '@playwright/test';

/** Each takes a while on a busy host: the shell's stream is opened again up to 5 s after an attempt that failed. */
const TIMEOUT = 30_000;

export class Hearing {
  constructor(private readonly page: Page) {}

  /** Resolves once the page misses no event of any channel that it follows, those of `channels` among them. */
  async live(...channels: string[]): Promise<void> {
    await this.until(channels, false);
  }

  /** Resolves once it does so and every read of its is through, those that it makes again for it too. */
  async settled(...channels: string[]): Promise<void> {
    await this.until(channels, true);
  }

  /** Resolves once the page knows that it hears nothing any more. */
  async lost(): Promise<void> {
    await this.page.waitForFunction(() => window.__followedChannels!().every(({ live }) => !live), undefined, { timeout: TIMEOUT });
  }

  private async until(channels: string[], read: boolean): Promise<void> {
    await this.page.waitForFunction(
      ([wanted, through]) => {
        const followed = window.__followedChannels?.() ?? [];
        const live = followed.length > 0 && followed.every((each) => each.live) && wanted.every((channel) => followed.some((each) => each.channels.includes(channel)));
        return live && (!through || window.__queriesUnderWay!() === 0);
      },
      [channels, read] as const,
      { timeout: TIMEOUT },
    );
  }
}
