/**
 * Factory for test authentication, by Core's endpoints for it: the worker's Core signs a test person in
 * at the page's origin (tests/support/core.ts), with the tokens and the cookies of a real sign-in, and
 * the app's backend checks them as it checks any.
 *
 * Uses Playwright's Page to make requests through the browser context,
 * ensuring cookies are shared with subsequent page navigations.
 */

import { randomUUID } from 'node:crypto';
import type { APIRequestContext, APIResponse, Page } from '@playwright/test';

export interface TestUserOptions {
  subject?: string;
  name?: string | null;
  email?: string | null;
  roles?: string[];
  /** How many seconds its access token lasts, 300 unless given; below zero for one that has run out. */
  expiresIn?: number;
}

/**
 * Signs a test person in on `request`, a browser's or a context of its own, at Core as the page's origin
 * `baseUrl` reaches it. The cookies are the host's, so that the app's backend at its own port gets them too.
 */
export async function createSession(request: APIRequestContext, baseUrl: string, options: TestUserOptions = {}): Promise<void> {
  const response = await request.post(`${baseUrl}/api/core/testing/auth/session`, {
    data: {
      subject: options.subject ?? `test-user-${randomUUID()}`,
      name: options.name,
      email: options.email,
      roles: options.roles ?? [],
      expires_in: options.expiresIn,
    },
  });

  if (!response.ok()) {
    throw await requestError('Failed to create test session', response);
  }
}

export class AuthFactory {
  private away = false;

  constructor(
    private baseUrl: string,
    private page: Page,
  ) {}

  /**
   * Create an authenticated session with controllable user fields.
   * Sets the sign-in's cookies, which /api/core/ui/auth/self and the app's backend will recognize.
   */
  async createSession(options: TestUserOptions = {}): Promise<void> {
    await createSession(this.page.request, this.baseUrl, options);
  }

  /**
   * Clear the current session for test isolation.
   * Ends the sign-in at Core and clears the browser's cookies.
   */
  async clearSession(): Promise<void> {
    await this.ask('Failed to clear test session', 'POST', 'auth/clear');
    await this.page.context().clearCookies();
  }

  /**
   * Force /api/core/ui/auth/self to return a specific error status on the next request.
   * The error is single-shot — subsequent requests resume normal behavior.
   */
  async forceError(status: number): Promise<void> {
    await this.ask('Failed to configure auth error', 'POST', `auth/force-error?status=${status}`);
  }

  /** Has Keycloak away, which answers every call of Core's with an error, until `keycloakBack()` or the test's end. */
  async keycloakAway(): Promise<void> {
    this.away = true;
    await this.ask('Failed to take Keycloak away', 'POST', 'keycloak/outage', {});
  }

  /** Has Keycloak answer again. */
  async keycloakBack(): Promise<void> {
    await this.ask('Failed to have Keycloak back', 'DELETE', 'keycloak/outage');
    this.away = false;
  }

  /** What the worker's next test finds as this one did. */
  async restore(): Promise<void> {
    if (this.away) await this.keycloakBack();
  }

  /** Has Keycloak refuse to renew any sign-in there is. */
  async endSignIns(): Promise<void> {
    await this.ask('Failed to end the sign-ins', 'DELETE', 'keycloak/sign-ins');
  }

  private async ask(failure: string, method: string, path: string, data?: object): Promise<void> {
    const response = await this.page.request.fetch(`${this.baseUrl}/api/core/testing/${path}`, { method, data });
    if (!response.ok()) {
      throw await requestError(failure, response);
    }
  }
}

/** An error naming the failed request, with the backend's response body. */
async function requestError(what: string, response: APIResponse): Promise<Error> {
  let body = '';
  try {
    body = await response.text();
  } catch {
    // The body is a diagnostic; the status still says what failed.
  }
  return new Error(`${what}: ${response.status()} ${response.statusText()}\n${body}`);
}
