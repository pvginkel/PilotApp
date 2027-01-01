/**
 * The page server's `/version.json` by a spec's word, as after a roll of Core's: the page itself stays the one that it
 * is (vite-plugin-extensions.ts). The fixture has the page's own version there again after a spec.
 */

import { expect, type Page } from '@playwright/test';
import { makeUnique } from './helpers';

export class PageServer {
  private hasOther = false;

  constructor(
    private readonly page: Page,
    private readonly frontendUrl: string,
  ) {}

  /** It has a newer version of the page. */
  async release(): Promise<void> {
    const response = await this.page.request.put(`${this.frontendUrl}/version.json`, { data: { version: makeUnique('newer') } });
    expect(response.status()).toBe(204);
    this.hasOther = true;
  }

  async clearUp(): Promise<void> {
    if (this.hasOther) expect((await this.page.request.delete(`${this.frontendUrl}/version.json`)).status()).toBe(204);
  }
}
