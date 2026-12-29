/**
 * The dashboard engine's timeout (F154.5), its holds and the size of a batch of texts, for a spec: set on the
 * worker's backend through PUT /api/projects/testing/dashboard-bounds, for the reads that start from then on.
 * The fixture gives the backend back what it booted with after the spec, so every other spec meets
 * that.
 */

import { expect, type Page } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';

type Bounds = Pick<components['schemas']['DashboardBoundsSchema.467cb1a'], 'timeout_seconds' | 'hold' | 'strip' | 'batch'>;

/** Shorter than any read takes: the engine refuses each at its start, `QUERY_TIMEOUT`. */
export const NONE_LEFT = 1e-9;

export class DashboardBounds {
  constructor(
    private readonly page: Page,
    private readonly backendUrl: string,
  ) {}

  /**
   * The engine's bounds, each left out the one the backend booted with: its timeout; `hold`, By's counts
   * waiting after their first statement until the next `set`; `strip`, a series' events strip `held` until
   * then or `refused`, its series answered; and `batch`, how many calls' texts the reader is given at a
   * time.
   */
  async set(bounds: Bounds): Promise<void> {
    const response = await this.page.request.put(`${this.backendUrl}/api/projects/testing/dashboard-bounds`, { data: bounds });
    expect(response.status(), await response.text()).toBe(200);
  }
}
