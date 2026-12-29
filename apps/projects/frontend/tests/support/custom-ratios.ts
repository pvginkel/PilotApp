/**
 * The dashboard's custom ratios as a spec makes them (F155.1, F155.3): a person's, for everyone,
 * through the API, as the signed-in person, each under a name of the spec's own, since every spec of
 * a worker shares its record.
 */

import { expect, type Page } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';

type Made = components['schemas']['CustomRatioSchema.b67cf98'];
type Write = components['schemas']['CustomRatioWriteSchema.ddf95d6'];

export class CustomRatios {
  constructor(
    private readonly page: Page,
    private readonly backendUrl: string,
  ) {}

  /** A person's ratio made; answers it as the server holds it. */
  async make(ratio: Write): Promise<Made> {
    const response = await this.page.request.post(`${this.backendUrl}/api/projects/ui/dashboard/custom-ratios`, { data: ratio });
    expect(response.status(), await response.text()).toBe(201);
    return (await response.json()) as Made;
  }
}
