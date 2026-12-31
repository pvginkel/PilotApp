/**
 * Who gets into the page, by the real Core: nobody signed in goes to Keycloak's form and comes back to the address
 * they asked for, an account without the role gets no further than its screen, and an error of Core's has its own,
 * with a Retry; and signing out. What the screens say is src/components/auth/auth-screens.browser.test.tsx's.
 */

import { expect, test } from '../support/fixtures';
import { fillIn } from '../support/keycloak-form';

test.describe('The page', () => {
  test('leads somebody who is not signed in to the form, and from there to the address they asked for, with what is behind its #', { tag: ['@core', '@auth'] }, async ({
    page,
    shell,
    handleStep,
    frontendUrl,
  }) => {
    const address = `${frontendUrl}/harbour/ships?filter=active&sort=name#L10%20-%2012`;
    await page.goto(address);
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
    expect(new URL(page.url()).origin).not.toBe(frontendUrl);

    await fillIn(page, { name: 'Grace Hopper' });
    await expect(handleStep.field).toHaveValue('grace');
    await expect(shell.userName).toHaveText('Grace Hopper');
    expect(page.url()).toBe(address);
  });

  test('says that an account without the role has no access, and signs it out', { tag: '@auth' }, async ({ page, auth, shell, frontendUrl }) => {
    await auth.createSession({ name: 'No Roles', roles: [] });
    await page.goto('/');
    await expect(shell.noAccess).toContainText('No Access');
    await expect(shell.topBar).toHaveCount(0);

    await shell.noAccess.getByRole('button', { name: 'Log Out' }).click();
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
    expect(await page.context().cookies(frontendUrl)).toEqual([]);
  });

  test('says that Core failed, and opens on Retry once it answers', { tag: '@wire' }, async ({ page, auth, people, shell }) => {
    await people.signIn({ name: 'Retry User' });
    await auth.forceError(500);
    await page.goto('/');
    await expect(shell.error).toContainText('The server encountered an error.');

    await shell.error.getByRole('button', { name: 'Retry' }).click();
    await expect(shell.userName).toHaveText('Retry User');
  });

  test('Sign out in the avatar’s menu ends the sign-in, at Keycloak too', { tag: '@auth' }, async ({ page, people, shell, frontendUrl }) => {
    await people.signIn();
    await shell.open('/harbour?at=camp');
    await shell.user.click();
    const left = page.waitForRequest((request) => new URL(request.url()).pathname === '/api/core/testing/keycloak/protocol/openid-connect/logout');
    await shell.signOut.click();
    await left;

    // Back at Pilot's bare address nobody is signed in, and the form asks for somebody.
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
    expect(await page.context().cookies(frontendUrl)).toEqual([]);
  });
});
