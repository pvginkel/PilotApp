/**
 * Signing a spec in as a fresh person: at their first sign-in, or with a handle chosen through
 * POST /api/core/ui/people/self/handle, the path the handle step takes. A sign-in writes no person; the handle
 * puts them on the record, in the lowest free avatar slot.
 */

import { expect, type Page } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { makeUnique } from './helpers';
import type { AuthFactory } from './helpers/auth-factory';

type Self = components['schemas']['SelfResponseSchema.f477a1d'];

interface FirstSignIn {
  /** The token's name; null for a token that carries none. */
  name?: string | null;
  /** The token's subject, a fresh one's by default: the same subject signs the same person in again. */
  subject?: string;
}

interface SignIn {
  name?: string;
  handle?: string;
  subject?: string;
}

export class People {
  constructor(
    private readonly page: Page,
    private readonly auth: AuthFactory,
    private readonly frontendUrl: string,
  ) {}

  /** A fresh person signed in for the first time: no handle chosen, no slot taken. */
  async firstSignIn({ name = 'Test Person', subject }: FirstSignIn = {}): Promise<void> {
    await this.auth.createSession({ subject, name, roles: ['editor'] });
  }

  /** A fresh person who has chosen their handle, as the record holds them. */
  async signIn({ name = 'Test Person', handle = makeUnique('p', 8), subject }: SignIn = {}): Promise<Self> {
    await this.firstSignIn({ name, subject });
    const response = await this.page.request.post(`${this.frontendUrl}/api/core/ui/people/self/handle`, { data: { handle } });
    expect(response.status(), await response.text()).toBe(201);
    return (await response.json()) as Self;
  }

  /**
   * The access token of `subject`, the person signed in, has run out, as on a page that slept for longer than one
   * lasts: the browser has dropped it, and has the refresh token still.
   */
  async signInRanOut({ name = 'Test Person', subject }: { name?: string; subject: string }): Promise<void> {
    await this.auth.createSession({ subject, name, roles: ['editor'], expiresIn: -1 });
  }

  /** Another person on the record, who holds `handle`; the spec stays signed in as it was. */
  async other(handle: string): Promise<void> {
    const response = await this.page.request.post(`${this.frontendUrl}/api/core/testing/people`, { data: { handle } });
    expect(response.status(), await response.text()).toBe(201);
  }

  /** The signed-in person as Core reads them. */
  async self(): Promise<Self> {
    const response = await this.page.request.get(`${this.frontendUrl}/api/core/ui/people/self`);
    expect(response.status(), await response.text()).toBe(200);
    return (await response.json()) as Self;
  }
}
