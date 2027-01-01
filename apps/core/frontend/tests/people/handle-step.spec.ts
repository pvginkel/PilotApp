/**
 * The handle step (F137): at a first sign-in it stands in the place of all that is under the bar, on a phone under
 * the home's head, until the person has chosen their handle; a handle refused leaves it standing. What it says
 * and its field are src/components/people/handle-page.browser.test.tsx's, and the avatar's menu that works over it
 * src/components/shell/avatar-menu.browser.test.tsx's.
 */

import type { FormTestEvent } from '@/lib/test/test-events';
import { expect, test } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';

const DESK = { width: 1280, height: 800 };
const PHONE = { width: 390, height: 800 };

test.describe('The handle step', () => {
  test('Enter chooses the handle, by which the page opens at the address asked for, the app’s frame not made before, nor anything asked of today’s app', { tag: ['@core', '@wire'] }, async ({
    page,
    people,
    shell,
    handleStep,
    apps,
  }) => {
    const ofProjects: string[] = [];
    page.on('request', (request) => {
      if (new URL(request.url()).pathname.startsWith('/api/projects/')) ofProjects.push(request.url());
    });
    await people.firstSignIn({ name: 'Ada Lovelace' });
    await shell.open('/harbour?at=camp#tent-2');
    await expect(handleStep.field).toHaveValue('ada');
    await expect(shell.avatar).toHaveText('AL');
    await expect(shell.avatar).not.toHaveAttribute('data-colour');
    await expect(page.locator('iframe')).toHaveCount(0);
    await expect(apps.entries).toHaveCount(0);
    await expect(shell.usage).toHaveCount(0);
    expect(ofProjects).toEqual([]);

    const handle = makeUnique('ada', 8);
    await handleStep.field.fill(handle);
    await handleStep.field.press('Enter');
    await waitTestEvent<FormTestEvent>(page, 'form', (event) => event.formId === 'people.handle' && event.phase === 'success');

    await expect(handleStep.root).toHaveCount(0);
    await expect(shell.avatar).toHaveAttribute('data-colour', /^[1-6]$/);
    await expect(page).toHaveURL('/harbour?at=camp#tent-2');
    await expect(apps.harbour.address).toHaveText('/harbour?at=camp#tent-2');
    await expect(apps.entry('Harbour')).toBeVisible();
    await expect(shell.usage).toBeVisible();

    // Fixed once chosen: the next sign-in opens the page.
    await shell.open();
    await expect(shell.topBar).toBeVisible();
    await expect(handleStep.root).toHaveCount(0);
    expect((await people.self()).handle).toBe(handle);
  });

  test('refuses a handle off the pattern, Pilot’s and a taken one, with the reason, and stays', { tag: '@wire' }, async ({ page, people, shell, handleStep }) => {
    const taken = makeUnique('taken', 8);
    await people.firstSignIn({ name: 'Ada Lovelace' });
    await people.other(taken);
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
    expect((await people.self()).handle).toBeNull();
  });

  test('stands on a phone under the head of its home, which goes with it', { tag: '@flow' }, async ({ page, people, shell, handleStep, apps }) => {
    await page.setViewportSize(PHONE);
    await people.firstSignIn({ name: 'Ada Lovelace' });
    await shell.open();
    await expect(shell.topBar).toHaveCount(0);
    await expect(shell.homeHead).toBeVisible();
    await expect(shell.usage).toHaveCount(0);

    // It starts anew as the window crosses a phone's width, under the bar that it then has.
    await expect(handleStep.field).toHaveValue('ada');
    for (const [size, bar, other] of [
      [DESK, shell.topBar, shell.homeHead],
      [PHONE, shell.homeHead, shell.topBar],
    ] as const) {
      await handleStep.field.fill('grace');
      await page.setViewportSize(size);
      await expect(bar).toBeVisible();
      await expect(other).toHaveCount(0);
      await expect(handleStep.field).toHaveValue('ada');
      await expect(handleStep.field).toBeFocused();
    }

    // The app, which has the head there again at its home, comes only once it was seen to go.
    await apps.answers('harbour', 'late');
    await handleStep.field.fill(makeUnique('p', 8));
    await handleStep.choose.click();
    await expect(handleStep.root).toHaveCount(0);
    await expect(shell.homeHead).toHaveCount(0);
    await apps.answers('harbour', 'well');
    await expect(apps.harbour.name).toBeVisible();
    await expect(shell.homeHead.getByTestId('shell.usage')).toBeVisible();
    await expect(apps.tabs).toBeVisible();
  });
});
