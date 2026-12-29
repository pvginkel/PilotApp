/**
 * The requests that a test's pages make to the API, held to its routes (api-routes.ts): one to a path that no
 * route has fails the test, whatever the test is about. What a page asks of a thing that is gone is none, since
 * its route answers that. So does one that is not the page's to make, outside the screen's own address and what it
 * asks Core for the sign-in and the person: what the screen and another program both call answers at the address of each, so a
 * page that asks at the other's would look right. The service worker's requests are held to the same. No request of
 * a SharedWorker's is seen here (infrastructure/sse/sse-connectivity.spec.ts has the address of its stream).
 */

import { expect, type BrowserContext } from '@playwright/test';
import { isRouted, isThePages } from './api-routes';

/** Where Keycloak sends a browser that signed in, which no page asks for. */
const WAY_BACK = '/api/core/public/auth/callback';

export class RouteGuard {
  private readonly asked: { method: string; path: string }[] = [];
  private readonly noIds = new Set<string>();

  constructor(private readonly origin: string) {}

  /** Holds the requests of every page of `context`, from the call on. */
  readonly watch = (context: BrowserContext): void => {
    context.on('request', (request) => {
      const { origin, pathname } = new URL(request.url());
      if (origin === this.origin && /^\/api(\/|$)/.test(pathname) && pathname !== WAY_BACK) this.asked.push({ method: request.method(), path: pathname });
    });
  };

  /** The test gives its page `given` where an address takes an id: a request with it, which no route takes, is held to the path with an id there. */
  givenForAnId(given: string): void {
    this.noIds.add(given);
  }

  /** Fails the test where a page of its asked for a path that no route has, or that is not the page's to ask for. */
  expectRouted(): void {
    const withIds = (path: string) => path.split('/').map((part) => (this.noIds.has(part) ? '*' : part)).join('/');
    const unrouted = this.asked.filter(({ method, path }) => !isRouted(method, withIds(path))).map(({ method, path }) => `${method} ${path}`);
    expect(unrouted, `No route of the API has: ${unrouted.join(', ')}`).toEqual([]);
    const elsewhere = this.asked.filter(({ method, path }) => !isThePages(method, path)).map(({ method, path }) => `${method} ${path}`);
    expect(elsewhere, `Neither at the screen's own address nor of Core for the sign-in or the person: ${elsewhere.join(', ')}`).toEqual([]);
  }
}
