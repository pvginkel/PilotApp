/**
 * The routes of the API as the specs know them (api-routes.ts), over the description the backend commits: which
 * request has one, and that a path none has is refused where a spec names it. That a page's request to one fails
 * its spec is tests/infrastructure/route-guard.spec.ts's.
 */

import { describe, expect, test } from 'vitest';
import { apiParts, apiPath, isRequestTo, isRouted } from './api-routes';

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
