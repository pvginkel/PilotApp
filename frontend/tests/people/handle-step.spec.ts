/**
 * The handle step (F137): at a first sign-in it stands under the top bar, on a phone under the top
 * bar's block of colour, whose user menu works there, and the app opens once the person has chosen
 * their handle, the usage ring and the notifications' offer with it.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';
import type { FormTestEvent } from '@/lib/test/test-events';

test.describe('The handle step', () => {
  test('opens at a first sign-in under the top bar, and nothing else of the app does', async ({ people, shell, handleStep }) => {
    await people.firstSignIn({ name: 'Ada Lovelace' });
    await shell.open();

    await expect(shell.topBar).toBeVisible();
    await expect(handleStep.heading).toHaveText('Choose your handle');
    await expect(handleStep.root).toContainText('Lower-case letters, digits and hyphens. Once chosen, it cannot be changed.');
    await expect(handleStep.field).toHaveAccessibleName('Handle');
    await expect(shell.app).toHaveCount(0);
    await expect(shell.drawerToggle).toHaveCount(0);
  });

  test("prefills the field with the name's first word, made to fit a handle", async ({ people, shell, handleStep }) => {
    await people.firstSignIn({ name: 'Ádám Smith' });
    await shell.open();

    await expect(handleStep.field).toHaveValue('adam');
    await expect(handleStep.field).toBeFocused();
  });

  test("has the text field's look: one line, its button in view", async ({ page, people, shell, handleStep }) => {
    await people.firstSignIn();
    await shell.open();

    await expect(handleStep.field).toHaveJSProperty('tagName', 'INPUT');
    await expect(handleStep.field).toHaveCSS('height', '38px');
    await expect(handleStep.choose).toHaveCSS('height', '38px');
    const field = (await handleStep.field.boundingBox())!;
    const button = (await handleStep.choose.boundingBox())!;
    expect(button.y).toBe(field.y);
    expect(button.x).toBeGreaterThan(field.x + field.width);

    await page.setViewportSize({ width: 390, height: 800 });
    await expect(handleStep.choose).toBeInViewport({ ratio: 1 });
  });

  test("the top bar's menu works there: the name and Sign out, no Profile", async ({ page, people, shell }) => {
    await people.firstSignIn({ name: 'Ada Lovelace' });
    await shell.open();

    await shell.user.click();
    await expect(shell.profileName).toHaveText('Ada Lovelace');
    await expect(shell.profileMenu.getByRole('menuitem')).toHaveText(['Sign out']);
    const signOut = page.waitForRequest((request) => request.url().includes('/api/auth/logout'));
    await shell.signOut.click();
    await signOut;
  });

  test("on a phone stands under the top bar's block of colour, its menu the theme and Sign out", async ({ page, people, shell, handleStep }) => {
    await page.setViewportSize({ width: 390, height: 800 });
    await people.firstSignIn({ name: 'Ada Lovelace' });
    await shell.open();

    await expect(handleStep.heading).toHaveText('Choose your handle');
    await expect(shell.topBar).toHaveCount(0);
    await expect(shell.home).toHaveCount(0);
    await expect(shell.homeButton).toHaveCount(0);
    expect(await shell.homeHead.boundingBox()).toMatchObject({ x: 0, y: 0, width: 390 });
    await expect(shell.homeBrand).toHaveText('Pilot');
    expect((await handleStep.root.boundingBox())!.y).toBeGreaterThanOrEqual((await shell.homeHead.boundingBox())!.height);

    await shell.user.click();
    await expect(shell.theme).toBeVisible();
    await expect(shell.profileMenu.getByRole('menuitem')).toHaveText(['Sign out']);
    await shell.theme.selectOption('dark');
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
    const signOut = page.waitForRequest((request) => request.url().includes('/api/auth/logout'));
    await shell.signOut.click();
    await signOut;
  });

  test('Enter chooses the handle, and the app opens on the address asked for', { tag: '@core' }, async ({
    page,
    people,
    shell,
    handleStep,
    profile,
    usage,
    browserPush,
  }) => {
    await browserPush.install();
    await people.firstSignIn({ name: 'Ada Lovelace' });
    await shell.open('/profile');
    await expect(handleStep.field).toHaveValue('ada');
    await expect(profile.root).toHaveCount(0);
    // Neither the usage ring nor the notifications' offer stands before the app is open.
    await expect(usage.ring).toHaveCount(0);
    await expect(shell.offer).toHaveCount(0);

    const handle = makeUnique('ada', 8);
    await handleStep.field.fill(handle);
    await handleStep.field.press('Enter');
    await waitTestEvent<FormTestEvent>(page, 'form', (event) => event.formId === 'people.handle' && event.phase === 'success');

    await expect(handleStep.root).toHaveCount(0);
    await expect(shell.app).toBeVisible();
    await expect(profile.handle).toHaveText(handle);
    await expect(shell.avatar).toHaveText('AL');
    await expect(shell.avatar).toHaveAttribute('data-colour', /^[1-6]$/);
    await expect(usage.ring).toBeVisible();
    await expect(shell.offer).toBeVisible();

    // Fixed once chosen: the next sign-in opens the app.
    await shell.open();
    await expect(shell.app).toBeVisible();
    await expect(handleStep.root).toHaveCount(0);
    expect((await people.self()).handle).toBe(handle);
  });

  test('without a name on the token it starts empty, and the handle becomes the name', async ({ people, shell, handleStep }) => {
    await people.firstSignIn({ name: null });
    await shell.open();

    await expect(handleStep.field).toHaveValue('');
    await expect(handleStep.choose).toBeDisabled();
    const handle = makeUnique('nameless', 6);
    await handleStep.field.fill(handle);
    await handleStep.choose.click();

    await expect(shell.app).toBeVisible();
    await expect(shell.userName).toHaveText(handle);
    await expect(shell.avatar).toHaveAttribute('title', handle);
  });

  test('refuses a handle off the pattern, Pilot’s and a taken one, with the reason, and stays', async ({ page, people, shell, handleStep, usage }) => {
    const taken = makeUnique('taken', 8);
    await people.other(taken);
    await people.firstSignIn({ name: 'Ada Lovelace' });
    await shell.open();

    const refusals = [
      ['Ada', 'a handle holds only lower-case letters, digits and hyphens'],
      ['agent', "it is Pilot's"],
      [taken, 'another person has it'],
    ];
    for (const [handle, reason] of refusals) {
      await handleStep.field.fill(handle);
      await handleStep.field.press('Enter');
      const toast = page.getByTestId('app-shell.toast.item').filter({ hasText: `Cannot choose the handle '${handle}' because ${reason}` });
      await expect(toast).toBeVisible();
      await expect(handleStep.field).toHaveValue(handle);
      await expect(handleStep.choose).toBeEnabled();
    }
    await expect(shell.app).toHaveCount(0);
    expect((await people.self()).handle).toBeNull();

    // On a phone it stands under the home's head, which has no usage ring before the app is open.
    await page.setViewportSize({ width: 390, height: 800 });
    await expect(shell.homeHead).toBeVisible();
    await expect(handleStep.heading).toHaveText('Choose your handle');
    await expect(shell.home).toHaveCount(0);
    await expect(usage.ring).toHaveCount(0);
  });
});
