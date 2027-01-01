/**
 * The page where today's app doesn't answer, of which it has the usage ring, the switch for joining projects and this
 * browser's notifications (src/exceptions/): it stands without what it can't read of them, and asks again until it can.
 * Nothing of that app runs in this suite. What the three do with it is its own browser suite's to show.
 */

import { stopClock } from '../support/clock';
import { expect, test } from '../support/fixtures';
import { expectConsoleError } from '../support/helpers';

const USAGE = '/api/projects/ui/usage';
const SUBSCRIPTIONS = '/api/projects/ui/people/self/push-subscriptions';
const ENDPOINT = 'https://push.example/ada';

test('it stands without what it can’t read there, with the rest of it as ever, and asks again every five seconds', { tag: ['@core', '@flow'] }, async ({ page, people, shell, apps, profile }) => {
  await expectConsoleError(page, /502/);
  await apps.answers('projects', 'not');
  await people.signIn();
  await page.clock.install();
  const asked: string[] = [];
  page.on('response', (response) => {
    if (response.status() === 502) asked.push(new URL(response.url()).pathname);
  });
  await shell.open('/harbour');
  await apps.areAt('harbour', '/harbour');
  await stopClock(page);
  await expect(shell.usage).toHaveAccessibleName('The week’s usage: no figure to show');
  await expect(shell.offer).toHaveCount(0);

  await expect.poll(() => asked.filter((path) => path === USAGE)).not.toHaveLength(0);
  for (let turn = 0; turn < 3; turn++) {
    const before = asked.filter((path) => path === USAGE).length;
    await page.clock.runFor(5000);
    await expect.poll(() => asked.filter((path) => path === USAGE).length).toBeGreaterThan(before);
  }

  await page.clock.resume();
  await shell.user.click();
  await shell.profile.click();
  await expect(profile.joinCalls).toBeHidden();
  await expect(profile.device).toBeDisabled();
  await profile.turnAlarms();
  await expect(profile.alarms).toHaveAttribute('aria-checked', 'false');
  await expect(page.getByTestId('app-shell.toast.item')).toHaveCount(0);
});

test('a press on the alarms waits for none of its answers', { tag: '@flow' }, async ({ people, shell, apps, profile }) => {
  await apps.answers('projects', 'late');
  await people.signIn();
  await shell.open('/profile');
  for (const checked of ['false', 'true']) {
    await profile.turnAlarms();
    await expect(profile.alarms).toHaveAttribute('aria-checked', checked);
  }
});

test('Esc closes what is open in the app first, and then the ring’s popover', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  await apps.harbour.button('Manifest').click();
  await expect(apps.harbour.manifest).toBeVisible();
  await shell.usage.press('Enter');
  await expect(shell.usagePopover).toContainText('No figures to show yet');
  await apps.harbour.button('Manifest').focus();

  await page.keyboard.press('Escape');
  await expect(apps.harbour.manifest).toHaveCount(0);
  await expect(shell.usagePopover).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(shell.usagePopover).toHaveCount(0);
});

test('Sign out from a browser with notifications signs nobody out where it can’t take the browser off them, and says so', { tag: '@flow' }, async ({ page, people, shell, apps, device, toastHelper }) => {
  await expectConsoleError(page, /502/);
  await device.hasSubscription(ENDPOINT);
  await apps.answers('projects', 'not');
  await people.signIn();
  await shell.open('/harbour');
  await apps.areAt('harbour', '/harbour');
  const left: string[] = [];
  page.on('request', (request) => {
    if (request.isNavigationRequest() && request.frame() === page.mainFrame()) left.push(new URL(request.url()).pathname);
  });

  const deleting = page.waitForRequest((request) => request.method() === 'DELETE');
  await shell.user.click();
  await shell.signOut.click();
  const { pathname, searchParams } = new URL((await deleting).url());
  expect([pathname, searchParams.get('endpoint')]).toEqual([SUBSCRIPTIONS, ENDPOINT]);
  await toastHelper.waitForToastWithText('Server error occurred. Please try again later.');
  await expect(shell.user).toBeVisible();
  expect(left).toEqual([]);
});
