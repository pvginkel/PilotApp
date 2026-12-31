/**
 * The pages' streams taken away by the worker's Core, as no page could: every stream ends or falls silent, and each
 * attempt to open another fails until `end()`. The fixture ends an outage that a spec left standing.
 */

import { expect, type Page } from '@playwright/test';
import { expectConsoleError } from './helpers';

export class Outage {
  private stands = false;

  constructor(
    private readonly page: Page,
    private readonly backendUrl: string,
  ) {}

  /** Every stream ends. */
  async drop(): Promise<void> {
    await this.start(false);
  }

  /** The open streams stay open and say nothing more, as a connection that died without a word. */
  async silence(): Promise<void> {
    await this.start(true);
  }

  async end(): Promise<void> {
    if (!this.stands) return;
    const response = await this.page.request.delete(this.address);
    expect(response.status()).toBe(204);
    this.stands = false;
  }

  private get address(): string {
    return `${this.backendUrl}/api/core/testing/sse/outage`;
  }

  private async start(silent: boolean): Promise<void> {
    // The browser says each attempt of the page's own that fails.
    await expectConsoleError(this.page, /503/);
    const response = await this.page.request.post(this.address, { data: { silent } });
    expect(response.status()).toBe(204);
    this.stands = true;
  }
}
