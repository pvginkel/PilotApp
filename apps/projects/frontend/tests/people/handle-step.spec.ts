/**
 * The handle step (F137): at a first sign-in it stands in the app's place, on a phone under the
 * home's head, and the app opens once the person has chosen their handle, the usage ring and the
 * notifications' offer with it; a handle refused leaves it standing. What it says and its field are
 * src/components/people/handle-page.browser.test.tsx's, and the user menu that works over it
 * src/components/shell/avatar-menu.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';
import type { FormTestEvent } from '@/lib/test/test-events';

test.describe('The handle step', () => {
  test('Enter chooses the handle, and the app opens on the address asked for', { tag: ['@core', '@wire'] }, async ({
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

  test('refuses a handle off the pattern, Pilot’s and a taken one, with the reason, and stays', { tag: '@wire' }, async ({ page, people, shell, handleStep, usage }) => {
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
