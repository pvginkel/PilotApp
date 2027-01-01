/**
 * The routes of the API as the specs know them (api-routes.ts), over the descriptions of it and of Core's: which
 * request has one, which the app's page may make and which the shell's, and that a path none has is refused where a spec
 * names it. That a page's request to one fails its spec is tests/infrastructure/route-guard.spec.ts's.
 */

import { describe, expect, test } from 'vitest';
import { apiParts, apiPath, isRequestTo, isRouted, isTheApps, isTheShells } from './api-routes';

const ID = '00000000-0000-4000-8000-000000000000';

describe('A request to the API', () => {
  test('has a route by its method and its path, an id where the route takes one', () => {
    expect(isRouted('GET', `/api/projects/ui/sessions/${ID}/records`)).toBe(true);
    expect(isRouted('POST', '/api/projects/ui/environments/example-recipebox/start')).toBe(true);
    expect(isRouted('GET', '/api/projects/testing/controller/environments/example/sessions')).toBe(true);
  });

  test('has none by another method, at a path that has moved, with no id where the route takes one, or with nothing where it takes more', () => {
    expect(isRouted('PUT', `/api/projects/ui/sessions/${ID}/records`)).toBe(false);
    expect(isRouted('GET', `/api/moved/sessions/${ID}/records`)).toBe(false);
    expect(isRouted('GET', '/api/projects/ui/sessions/first/records')).toBe(false);
    expect(isRouted('GET', '/api/projects/testing/controller')).toBe(false);
  });
});

describe('The app’s page', () => {
  test('asks Core for what signing in takes and for the person, each of it a route of Core’s', () => {
    const asked = [
      ['GET', '/api/core/ui/auth/login'],
      ['GET', '/api/core/ui/auth/logout'],
      ['GET', '/api/core/ui/auth/self'],
      ['POST', '/api/core/ui/auth/renew'],
      ['GET', '/api/core/ui/people/self'],
      ['POST', '/api/core/ui/people/self/handle'],
      ['PUT', '/api/core/ui/people/self/alarms'],
    ] as const;
    for (const [method, path] of asked) expect([isRouted(method, path), isTheApps(method, path)], path).toEqual([true, true]);
  });

  test('asks Core for nothing else, though it has a route, and no address of the API’s but the screen’s', () => {
    expect(isTheApps('GET', '/api/projects/ui/projects')).toBe(true);
    expect([isRouted('GET', '/api/core/ui/ui-setup'), isTheApps('GET', '/api/core/ui/ui-setup')]).toEqual([true, false]);
    expect([isRouted('GET', '/api/projects/projects'), isTheApps('GET', '/api/projects/projects')]).toEqual([true, false]);
    expect(isTheApps('GET', '/api/core/ui/auth/renew')).toBe(false);
    expect(isTheApps('POST', '/api/core/token')).toBe(false);
  });
});

describe('The shell’s page', () => {
  test('asks at the address of Core’s own screen, and of this app what Core keeps the description of, by the method too', () => {
    const asked = [
      ['GET', '/api/core/ui/conditions'],
      ['GET', '/api/projects/ui/usage'],
      ['PUT', '/api/projects/ui/people/self/join-calls'],
      ['POST', '/api/projects/ui/quota-overrules/allowance'],
      ['POST', '/api/projects/ui/quota-overrules/run_out'],
      ['POST', '/api/projects/ui/quota-overrules/7/take-back'],
    ] as const;
    for (const [method, path] of asked) expect([isRouted(method, path), isTheShells(method, path)], path).toEqual([true, true]);
  });

  test('asks nothing else of this app, though it has a route', () => {
    for (const [method, path] of [['GET', '/api/projects/ui/projects'], ['GET', '/api/projects/projects'], ['POST', '/api/projects/ui/usage']] as const) {
      expect(isTheShells(method, path), path).toBe(false);
    }
  });
});

describe('A path a spec names', () => {
  test('is itself where a route has it, `*` standing for a part', () => {
    for (const path of ['/api/projects/ui/usage', `/api/projects/ui/sessions/${ID}/records`, '/api/projects/ui/sessions/*/records', '/api/projects/ui/dashboard/*']) expect(apiPath(path)).toBe(path);
  });

  test('is refused where none has, before any request is looked at', () => {
    for (const named of [apiPath, apiParts, isRequestTo]) expect(() => named('/api/moved/*/records')).toThrow('No route of the API has /api/moved/*/records');
  });

  test('gives what a request’s has in place of each `*`, and nothing of another’s', () => {
    const blockOf = apiParts('/api/projects/ui/items/*/blocks/*/answer');
    expect(blockOf(`/api/projects/ui/items/${ID}/blocks/Q1/answer`)).toEqual([ID, 'Q1']);
    expect(blockOf(`/api/projects/ui/items/${ID}/blocks/Q1/done`)).toBeNull();
    expect(blockOf(`/api/projects/ui/items/${ID}`)).toBeNull();
  });
});
