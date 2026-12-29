/**
 * The requests that a test's pages make to the API, held to its routes (api-routes.ts): one to a path that no
 * route has fails the test, whatever the test is about. What a page asks of a thing that is gone is none, since
 * its route answers that.
 */

import { expect, type BrowserContext } from '@playwright/test';
import { isRouted } from './api-routes';

export class RouteGuard {
  private readonly asked: { method: string; path: string }[] = [];
  private readonly noIds = new Set<string>();

  constructor(private readonly origin: string) {}

  /** Holds the requests of every page of `context`, from the call on. */
  readonly watch = (context: BrowserContext): void => {
    context.on('request', (request) => {
      const { origin, pathname } = new URL(request.url());
      if (origin === this.origin && /^\/api(\/|$)/.test(pathname)) this.asked.push({ method: request.method(), path: pathname });
    });
  };

  /** The test gives its page `given` where an address takes an id: a request with it, which no route takes, is held to the path with an id there. */
  givenForAnId(given: string): void {
    this.noIds.add(given);
  }

  /** Fails the test where a page of its asked for a path that no route has. */
  expectRouted(): void {
    const withIds = (path: string) => path.split('/').map((part) => (this.noIds.has(part) ? '*' : part)).join('/');
    const unrouted = this.asked.filter(({ method, path }) => !isRouted(method, withIds(path))).map(({ method, path }) => `${method} ${path}`);
    expect(unrouted, `No route of the API has: ${unrouted.join(', ')}`).toEqual([]);
  }
}
