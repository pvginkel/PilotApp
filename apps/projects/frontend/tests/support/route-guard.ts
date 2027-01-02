/**
 * The requests that a test's pages make to the API, held to its routes (api-routes.ts): one to a path that no
 * route has fails the test, whatever the test is about. What a page asks of a thing that is gone is none, since
 * its route answers that. So does one that is not that page's to make: what the screen and another program both call
 * answers at the address of each, so a page that asks at the other's would look right. The app's page, in the shell's
 * frame, has the screen's own address and asks Core for nothing, and the shell's page around it has Core's screen and what
 * it asks of this app. A page that the tab itself goes to, as an attachment or the way to sign in, can be either's, and so
 * can what the service worker asks, which is the shell's and answers for the app's. No request of a SharedWorker's is seen
 * here, which the shell alone has.
 */

import { expect, type BrowserContext, type Request } from '@playwright/test';
import { isRouted, isTheApps, isTheShells } from './api-routes';

/** Where Keycloak sends a browser that signed in, which no page asks for. */
const WAY_BACK = '/api/core/public/auth/callback';

/** Whose each request can be, and who that is for the error's words. */
const ASKERS = {
  app: { may: (_: string, path: string) => isTheApps(path), whose: "the app's page's" },
  shell: { may: isTheShells, whose: "the shell's" },
  either: { may: (method: string, path: string) => isTheApps(path) || isTheShells(method, path), whose: "either page's" },
};

/** Whether the tab itself goes to a page by the request, and not a frame in it. */
function isTheTabs(request: Request): boolean {
  if (!request.isNavigationRequest()) return false;
  try {
    return request.frame().parentFrame() === null;
  } catch {
    // The first of a new tab's, which Playwright has no frame for yet.
    return true;
  }
}

function askerOf(request: Request): keyof typeof ASKERS {
  if (request.serviceWorker() !== null || isTheTabs(request)) return 'either';
  return request.frame().parentFrame() === null ? 'shell' : 'app';
}

export class RouteGuard {
  private readonly asked: { by: keyof typeof ASKERS; method: string; path: string }[] = [];
  private readonly noIds = new Set<string>();

  constructor(private readonly origin: string) {}

  /** Holds the requests of every page of `context`, from the call on. */
  readonly watch = (context: BrowserContext): void => {
    context.on('request', (request) => {
      const { origin, pathname } = new URL(request.url());
      if (origin === this.origin && /^\/api(\/|$)/.test(pathname) && pathname !== WAY_BACK) {
        this.asked.push({ by: askerOf(request), method: request.method(), path: pathname });
      }
    });
  };

  /** The test gives its page `given` where an address takes an id: a request with it, which no route takes, is held to the path with an id there. */
  givenForAnId(given: string): void {
    this.noIds.add(given);
  }

  /** Lets go of what was asked so far, for a test of the guard itself. */
  forget(): void {
    this.asked.length = 0;
  }

  /** Fails the test where a page of its asked for a path that no route has, or that is not that page's to ask for. */
  expectRouted(): void {
    const withIds = (path: string) => path.split('/').map((part) => (this.noIds.has(part) ? '*' : part)).join('/');
    const unrouted = this.asked.filter(({ method, path }) => !isRouted(method, withIds(path))).map(({ method, path }) => `${method} ${path}`);
    expect(unrouted, `No route of the API has: ${unrouted.join(', ')}`).toEqual([]);
    const elsewhere = this.asked.filter(({ by, method, path }) => !ASKERS[by].may(method, path)).map(({ by, method, path }) => `${method} ${path}, no address of ${ASKERS[by].whose}`);
    expect(elsewhere, `Asked at another program's address, or at another page's: ${elsewhere.join('; ')}`).toEqual([]);
  }
}
