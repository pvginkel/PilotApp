/**
 * Signing a spec in as a fresh person: at their first sign-in, or with a handle chosen through
 * POST /api/core/ui/people/self/handle, the path the handle step takes. A sign-in writes
 * no person; the handle puts them on the record, in the lowest free avatar slot. A session without
 * the editor role, for the API's refusals.
 *
 * Everybody is made at the worker's Core, which has the people, and the backend has them from there:
 * whoever calls it at their first call, and whoever only stands on the record by Core's event, which a
 * spec waits for before it names them (`other()`).
 */

import { randomUUID } from 'node:crypto';
import { expect, type APIRequestContext, type Page, type PlaywrightWorkerArgs } from '@playwright/test';
import type { components as CoreComponents } from '@/lib/api/generated/core-types';
import type { components } from '@/lib/api/generated/types';
import { createSession, type AuthFactory } from './helpers/auth-factory';
import { makeUnique } from './helpers';
import { PageFetches } from './network';

type Self = CoreComponents['schemas']['SelfResponseSchema.f477a1d'];
type JoinCalls = components['schemas']['JoinCallsSwitchSchema.d1d9f70'];
type CopiedPeople = components['schemas']['CopiedPeopleSchema.6d6b324'];

/**
 * The handle of the person signed in on `request`, chosen at Core as the page's origin `frontendUrl` reaches
 * it. They then make their first call to the backend, as their page does, by which it has them: from here on a
 * spec can name them on the record.
 */
export async function chooseHandle(request: APIRequestContext, backendUrl: string, frontendUrl: string, handle: string): Promise<Self> {
  const response = await request.post(`${frontendUrl}/api/core/ui/people/self/handle`, { data: { handle } });
  expect(response.status(), await response.text()).toBe(201);
  await joinsCalls(request, backendUrl);
  return (await response.json()) as Self;
}

/** Where the switch *Join projects started on my behalf* of the person signed in on `request` stands. */
async function joinsCalls(request: APIRequestContext, backendUrl: string): Promise<boolean> {
  const response = await request.get(`${backendUrl}/api/projects/ui/people/self/join-calls`);
  expect(response.status(), await response.text()).toBe(200);
  return ((await response.json()) as JoinCalls).join_calls;
}

// Generous: workers start their services side by side on a loaded machine.
const TOOK_TIMEOUT_MS = 30_000;

/** Whom the backend has of Core's Users, asked by somebody signed in on `request`. */
async function copied(request: APIRequestContext, backendUrl: string): Promise<CopiedPeople> {
  const response = await request.get(`${backendUrl}/api/projects/testing/people`);
  expect(response.status(), await response.text()).toBe(200);
  return (await response.json()) as CopiedPeople;
}

/**
 * Returns once a worker's backend has taken the Users of its Core, whom both have from their seeds: it
 * begins with all of them, so whoever is made at Core before that could be missing in what it was given.
 */
export async function tookCoresPeople(playwright: PlaywrightWorkerArgs['playwright'], backendUrl: string, frontendUrl: string): Promise<void> {
  const request = await playwright.request.newContext();
  try {
    await createSession(request, frontendUrl, { subject: `harness-${randomUUID()}`, name: 'Harness', roles: ['editor'] });
    await expect.poll(async () => (await copied(request, backendUrl)).up_to_event, { timeout: TOOK_TIMEOUT_MS }).not.toBeNull();
  } finally {
    await request.dispose();
  }
}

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
  private readonly fetches: PageFetches;

  constructor(
    private readonly page: Page,
    private readonly auth: AuthFactory,
    private readonly backendUrl: string,
    private readonly frontendUrl: string,
  ) {
    this.fetches = new PageFetches(page);
  }

  /** A fresh person signed in for the first time: no handle chosen, no slot taken. */
  async firstSignIn({ name = 'Test Person', subject }: FirstSignIn = {}): Promise<void> {
    await this.auth.createSession({ subject, name, roles: ['editor'] });
  }

  /**
   * The browser's session swapped for one without the editor role, the same subject's or a fresh
   * one's: every fetch the page sent before the call lands first, under the old session, and every
   * one it sent during the swap before the call returns. A read the window's focus asks for while
   * one of the same query is under way is that read: TanStack Query refetches on focus with
   * `cancelRefetch: false`.
   */
  async withoutRole({ name = 'Test Person', subject }: FirstSignIn = {}): Promise<void> {
    await this.fetches.landed();
    await this.auth.createSession({ subject, name, roles: [] });
    await this.fetches.landed();
  }

  /**
   * The access token of `subject`, the person signed in, has run out, as on a page that was left alone for longer
   * than one lasts: the browser has dropped it, and has the refresh token still.
   */
  async signInRanOut({ name = 'Test Person', subject }: { name?: string; subject: string }): Promise<void> {
    await this.auth.createSession({ subject, name, roles: ['editor'], expiresIn: -1 });
  }

  /** A fresh person who has chosen their handle, as the record holds them. */
  async signIn({ name = 'Test Person', handle = makeUnique('p', 8), subject }: SignIn = {}): Promise<Self> {
    await this.firstSignIn({ name, subject });
    return chooseHandle(this.page.request, this.backendUrl, this.frontendUrl, handle);
  }

  /** Another person on the record, who holds `handle`, named `name` or by the handle, and never calls; the spec stays signed in as it was. */
  async other(handle: string, name?: string): Promise<void> {
    await this.make('people', { handle, name });
    await expect.poll(async () => (await copied(this.page.request, this.backendUrl)).handles).toContain(handle);
  }

  /** A service user with `handle`, called `name`, as whom a session that signs in as `subject` calls; the backend has it from its first call on. */
  async serviceUser(handle: string, name: string, subject: string): Promise<void> {
    await this.make('service-users', { handle, name, subject });
  }

  /** The signed-in person as Core reads them. */
  async self(): Promise<Self> {
    const response = await this.page.request.get(`${this.frontendUrl}/api/core/ui/people/self`);
    expect(response.status(), await response.text()).toBe(200);
    return (await response.json()) as Self;
  }

  /** Where the signed-in person's switch *Join projects started on my behalf* stands, as the backend reads it. */
  joinsCalls(): Promise<boolean> {
    return joinsCalls(this.page.request, this.backendUrl);
  }

  /** Makes a User at Core whom nobody signs in as there. */
  private async make(kind: 'people' | 'service-users', data: object): Promise<void> {
    const response = await this.page.request.post(`${this.frontendUrl}/api/core/testing/${kind}`, { data });
    expect(response.status(), await response.text()).toBe(201);
  }
}
