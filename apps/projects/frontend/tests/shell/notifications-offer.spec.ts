/**
 * The shell's offer of the browser's notifications (F146.2): Turn on asks the permission from its
 * tap, on a phone as off one, and subscribes the browser with the worker's fake push service; after
 * that it never shows in that browser again, a load of the page included. That it goes with the
 * profile page's switch too is tests/people/profile.spec.ts's. Once it was answered with a key, the
 * next key is the app's.
 * What it says, where it stands, that Not now puts it away and that a refused permission has none are
 * the unit tests' beside it, in Core's src/exceptions/notifications-offer.browser.test.tsx.
 */

import { test, expect } from '../support/fixtures';
import { topPage } from '../support/framed-page';
import { makeUnique, waitTestEvent } from '../support/helpers';
import type { FormTestEvent } from '@/lib/test/test-events';

const SUBSCRIPTIONS = '/api/projects/ui/people/self/push-subscriptions';

test.describe("The notifications' offer", () => {
  test('Turn on asks the permission from its tap and writes the subscription; it never shows again', { tag: ['@core', '@wire'] }, async ({ page, people, around, profile, browserPush }) => {
    await browserPush.install();
    await people.signIn();
    await page.goto('/');
    await expect(around.offer).toBeVisible();
    // The phone's frame has it as well: it is answered there.
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(around.topBar).toHaveCount(0);
    const written = page.waitForRequest((request) => request.method() === 'POST' && new URL(request.url()).pathname === SUBSCRIPTIONS);
    const turnedOn = waitTestEvent<FormTestEvent>(topPage(page), 'form', (event) => event.formId === 'shell.notifications-offer' && event.phase === 'success');

    await around.offerOn.click();

    await expect(around.offer).toHaveCount(0);
    await turnedOn;
    expect(await browserPush.prompts()).toBe(1);
    expect((await written).postDataJSON()).toEqual(await browserPush.subscription());

    await profile.open();
    await expect(profile.device).toHaveAttribute('aria-checked', 'true');
    await expect(around.offer).toHaveCount(0);
  });

  test('Not now pressed with a key leaves the next one to the app, whose Esc closes what is open there', { tag: '@flow' }, async ({ page, people, projects, projectHead, around, browserPush }) => {
    await browserPush.install();
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Offered'), members: [me.handle!] });
    await projectHead.open(project);
    await projectHead.menuButton.click();
    await expect(projectHead.menu).toBeVisible();

    await around.offerNotNow.press('Enter');
    await expect(around.offer).toHaveCount(0);
    await expect(projectHead.menu).toBeVisible();
    await expect(topPage(page).getByTestId('shell.frame.projects')).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(projectHead.menu).toHaveCount(0);
  });
});
