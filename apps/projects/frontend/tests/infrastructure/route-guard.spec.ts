/**
 * The fixture that fails a spec whose page asks the API for a path that no route has, or at the address of
 * another program (`routeGuard`, tests/support/fixtures.ts). Each spec here that asks one does so under
 * `test.fail()`: it passes only as the fixture fails it. A request to a thing that is gone is answered `404`
 * too, by its route, and fails nothing; nor does one with no id where a route takes one, once the spec has said
 * what it gives there.
 */

import { randomUUID } from 'node:crypto';
import type { Page } from '@playwright/test';
import { expect, test } from '../support/fixtures';
import { createSession } from '../support/helpers/auth-factory';

/** The status of the page's own request for `path`. */
const asked = (page: Page, path: string) => page.evaluate(async (to) => (await fetch(to)).status, path);

test.describe('The fixture on the page’s requests', () => {
  test('fails a spec whose page asks for a path that no route has', { tag: '@harness' }, async ({ page, people, shell }) => {
    test.fail();
    await people.signIn();
    await shell.open();
    expect(await asked(page, '/api/projects/ui/none')).toBe(404);
  });

  test('fails a spec that does so in another browser', { tag: '@harness' }, async ({ browser, frontendUrl }) => {
    test.fail();
    const other = await browser.newContext({ baseURL: frontendUrl });
    await createSession(other.request, frontendUrl, { roles: ['editor'] });
    const page = await other.newPage();
    await page.goto('/');
    expect(await asked(page, '/api/projects/ui/none')).toBe(404);
    await other.close();
  });

  test('fails a spec whose page asks at the address of another program, which answers', { tag: '@harness' }, async ({ page, people, shell }) => {
    test.fail();
    await people.signIn();
    await shell.open();
    expect(await asked(page, '/api/projects/projects')).toBe(200);
  });

  test('passes one whose page asks for a thing that is gone', { tag: '@harness' }, async ({ page, people, shell }) => {
    await people.signIn();
    await shell.open();
    expect(await asked(page, `/api/projects/ui/projects/${randomUUID()}/timeline`)).toBe(404);
  });

  test('passes one that gives its page no id, as it says, where a route takes one', { tag: '@harness' }, async ({ page, people, shell, routeGuard }) => {
    await people.signIn();
    await shell.open();
    routeGuard.givenForAnId('camp');
    expect(await asked(page, '/api/projects/ui/projects/camp/timeline')).toBe(404);
  });

  test('fails one that says so where no route takes one', { tag: '@harness' }, async ({ page, people, shell, routeGuard }) => {
    test.fail();
    await people.signIn();
    await shell.open();
    routeGuard.givenForAnId('camp');
    expect(await asked(page, '/api/projects/ui/none/camp/timeline')).toBe(404);
  });
});
