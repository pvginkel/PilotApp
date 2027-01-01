/**
 * The page's connection to the server as a spec breaks it (F149): the stream of Pilot's page, which the shell
 * around the app has from the worker's Core, for every page of the worker at once. The fixture ends an outage that a spec
 * left standing.
 */

import { expect, type Page } from '@playwright/test';
import { expectConsoleError } from './helpers';

export class Outage {
  private under = false;

  constructor(
    private readonly page: Page,
    private readonly frontendUrl: string,
  ) {}

  /** The stream drops and stays down, each attempt to open it again failing, until `end()`. A page opened meanwhile has none. */
  async drop(): Promise<void> {
    await expectConsoleError(this.page, /503/);
    const response = await this.page.request.post(this.address, { data: { silent: false } });
    expect(response.status(), await response.text()).toBe(204);
    this.under = true;
  }

  async end(): Promise<void> {
    if (!this.under) return;
    const response = await this.page.request.delete(this.address);
    expect(response.status(), await response.text()).toBe(204);
    this.under = false;
  }

  private get address(): string {
    return new URL('/api/core/testing/sse/outage', this.frontendUrl).href;
  }
}

/** The test id of the element a press at the middle of the box would land on. */
export async function pressLandsOn(page: Page, box: { x: number; y: number; width: number; height: number }): Promise<string | null> {
  return page.evaluate(
    ([x, y]) => document.elementFromPoint(x, y)?.closest('[data-testid]')?.getAttribute('data-testid') ?? null,
    [box.x + box.width / 2, box.y + box.height / 2],
  );
}
