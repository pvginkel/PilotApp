/**
 * The sign-in gate, the template's, for an account the server lets nowhere. Its screens are
 * src/components/auth/auth-gate.browser.test.tsx's, and the server's failure
 * tests/infrastructure/auth/auth.spec.ts's.
 */

import { test, expect } from '../support/fixtures';

test.describe('The sign-in gate', () => {
  test("says an account with none of the app's roles has no access", { tag: ['@core', '@auth'] }, async ({ page, auth }) => {
    await auth.createSession({ name: 'No Roles', roles: [] });
    await page.goto('/');

    await expect(page.getByTestId('auth.gate.forbidden')).toBeVisible();
  });
});
