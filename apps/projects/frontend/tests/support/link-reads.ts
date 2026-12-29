/**
 * The hold on the reads of links (POST /api/projects/ui/permalinks/read), for a spec that sees the
 * page before a link's read answers: set on the worker's backend through PUT
 * /api/projects/testing/permalink-reads. The fixture ends it after the spec, so every other spec
 * meets the reads answered at once.
 */

import { expect, type Page } from '@playwright/test';

export class LinkReads {
  constructor(
    private readonly page: Page,
    private readonly backendUrl: string,
  ) {}

  /** Held, each read of links from then on waits until the hold ends; ended, every read waiting goes on. */
  async hold(held = true): Promise<void> {
    const response = await this.page.request.put(`${this.backendUrl}/api/projects/testing/permalink-reads`, { data: { held } });
    expect(response.status(), await response.text()).toBe(200);
  }
}
