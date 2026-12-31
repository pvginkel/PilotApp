/**
 * An app's call to its own backend that comes too late for the sign-in, with the real shell, the real Core and the tests'
 * harbour, whose backend checks a sign-in as every app's does: the shell renews it and the call is sent once more, with
 * its body, or asked again until the backend can check one. Which call waits for which renewal is pilot-core-frame's
 * signed-in-calls.test.ts's, and the renewal itself sign-in.spec.ts's.
 */

import { randomUUID } from 'node:crypto';
import type { Page } from '@playwright/test';
import { expect, test } from '../support/fixtures';
import { expectConsoleError } from '../support/helpers';
import { fillIn } from '../support/keycloak-form';

const BOOK = '/api/harbour/ui/book';
const RENEWAL = '/api/core/ui/auth/renew';

/** The status of each answer that the page and its frames get from here on to a call of this address. */
function answersTo(page: Page, address: string): number[] {
  const statuses: number[] = [];
  page.on('response', (response) => {
    if (new URL(response.url()).pathname === address) statuses.push(response.status());
  });
  return statuses;
}

test('is sent once more with its body once the shell has renewed the sign-in, and all that wait share the renewal', { tag: ['@core', '@auth'] }, async ({ page, people, shell, apps }) => {
  const subject = randomUUID();
  await people.signIn({ subject });
  await shell.open('/harbour');
  await shell.hasReadWhatStands();
  await apps.harbour.button('Sign the book').click();
  await expect(apps.harbour.book).toHaveText('200 Ada');

  await expectConsoleError(page, /401/);
  await people.signInRanOut({ subject });
  const [book, renewals] = [answersTo(page, BOOK), answersTo(page, RENEWAL)];
  await apps.harbour.button('Sign it, all three').click();
  await expect(apps.harbour.book).toHaveText('200 Ada, 200 Ada, 200 Ben, 200 Cleo');
  expect(renewals).toEqual([200]);
  expect([...book].sort()).toEqual([200, 200, 200, 401, 401, 401]);
  await expect(page).toHaveURL('/harbour');
});

test('that the app refuses again has that for its answer', { tag: '@auth' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  await expectConsoleError(page, /401/);
  await apps.answers('harbour', 'refusing');
  const [book, renewals] = [answersTo(page, BOOK), answersTo(page, RENEWAL)];
  await apps.harbour.button('Sign the book').click();
  await expect(apps.harbour.book).toHaveText('401');
  expect([book, renewals]).toEqual([[401, 401], [200]]);
  await expect(page).toHaveURL('/harbour');
});

test('to an app that can’t check a sign-in yet is sent again until it can, with no renewal', { tag: '@auth' }, async ({ page, people, shell, apps }) => {
  await page.clock.install();
  await people.signIn();
  await shell.open('/harbour');
  await expectConsoleError(page, /503/);
  await apps.answers('harbour', 'unchecked');
  const [book, renewals] = [answersTo(page, BOOK), answersTo(page, RENEWAL)];
  await apps.harbour.button('Sign the book').click();
  await expect.poll(() => book).toEqual([503]);
  await page.clock.runFor(1000);
  await expect.poll(() => book).toEqual([503, 503]);
  await expect(apps.harbour.book).toHaveText('');

  await apps.answers('harbour', 'well');
  await page.clock.runFor(2000);
  await expect(apps.harbour.book).toHaveText('200 Ada');
  expect([book, renewals]).toEqual([[503, 503, 200], []]);
});

test('leads to the form where the sign-in is over, and from there back to the address', { tag: '@auth' }, async ({ page, people, auth, shell, apps }) => {
  const subject = randomUUID();
  await people.signIn({ subject });
  await shell.open('/harbour/ships/7?wind=W#log');
  await shell.hasReadWhatStands();
  await expectConsoleError(page, /401/);
  await people.signInRanOut({ subject });
  await auth.endSignIns();
  await apps.harbour.button('Sign the book').click();
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await fillIn(page, { subject });
  await apps.areAt('harbour', '/harbour/ships/7?wind=W#log');
});
