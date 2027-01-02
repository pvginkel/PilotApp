/**
 * What the app's page server has in `version.json` by a spec's word, as after a roll of the app's: the page itself stays
 * the one that it is (vite-plugin-extensions.ts). The fixture has the page's own version there again after a spec.
 */

import { expect, type Page } from '@playwright/test';
import { makeUnique } from './helpers';

/** Where the version stands, which the page reads as its stream is back. */
export const VERSION = '/ui/projects/version.json';

export class PageServer {
  private hasOther = false;

  constructor(
    private readonly page: Page,
    private readonly frontendUrl: string,
  ) {}

  /** It has a newer version of the page. */
  async release(): Promise<void> {
    const response = await this.page.request.put(`${this.frontendUrl}${VERSION}`, { data: { version: makeUnique('newer') } });
    expect(response.status()).toBe(204);
    this.hasOther = true;
  }

  /** It has the page's own version again. */
  async clearUp(): Promise<void> {
    if (!this.hasOther) return;
    expect((await this.page.request.delete(`${this.frontendUrl}${VERSION}`)).status()).toBe(204);
    this.hasOther = false;
  }
}
