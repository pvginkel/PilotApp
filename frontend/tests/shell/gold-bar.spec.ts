/**
 * The gold bar (F125; UC *The gold bar*): with the controller unreachable, it shows in every open
 * browser, at once and with no reload, off a phone a badge in the top bar, on a phone, with no top
 * bar, a line; and it goes when the controller answers again. A stream that comes back up reads it
 * again, covering a turn missed while it was down (design 2 §6.2). What a badge and a line say, their
 * look and their places, and the flyout a line opens are gold-bar.browser.test.tsx's,
 * gold-bar-look.browser.test.tsx's, gold-bar-phone.browser.test.tsx's and
 * top-bar-badges.browser.test.tsx's, in src/components/shell/. That a controller which answers about
 * one environment turns nothing on (review O2) is
 * backend/tests/services/session_start/test_session_start_loop_placed.py's.
 */

import type { Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { waitForUiState } from '../support/helpers';
import { createDeploymentSseHelper } from '../support/helpers/deployment-sse';
import { ShellPage } from '../support/page-objects/shell-page';

const CLOCK = String.raw`\d\d:\d\d`;
const BADGE = new RegExp(`^Controller unreachable since ${CLOCK}$`);
const PHONE = { width: 390, height: 844 };

/** A browser of the same person's beside the spec's, open at `path` with its stream up. */
async function openAnother(page: Page, path: string): Promise<ShellPage> {
  const other = await page.context().newPage();
  const shell = new ShellPage(other);
  await other.goto(path);
  await expect(shell.user).toBeVisible();
  await createDeploymentSseHelper(other).ensureConnected();
  return shell;
}

test.describe('The gold bar', () => {
  test('shows the controller unreachable in every open browser, a badge in the top bar off a phone and a line on one, and goes when it answers', { tag: ['@core', '@live'] }, async ({
    page,
    people,
    shell,
    controller,
    deploymentSse,
  }) => {
    // The backend reads the controller answering at its fleet stream's reconnect, whose backoff
    // grows while the outage holds.
    test.setTimeout(90_000);
    await people.signIn();
    await shell.open('/profile');
    await deploymentSse.ensureConnected();
    await waitForUiState(page, 'shell.conditions', 'ready');
    const other = await openAnother(page, '/profile');
    await expect(shell.goldBadge('outage')).toHaveCount(0);

    await controller.outage(true);
    for (const each of [shell, other]) await expect(each.goldBadge('outage')).toHaveText(BADGE);
    await expect(shell.goldBar).toHaveCount(0);

    // A browser opened while it holds reads it as it opens.
    const late = await openAnother(page, '/profile');
    await expect(late.goldBadge('outage')).toHaveText(BADGE);

    // On a phone: no top bar and no badge, a line with the badge's words.
    await page.setViewportSize(PHONE);
    await expect(shell.goldLine('outage')).toHaveText('Controller unreachable');
    await expect(shell.topBar).toHaveCount(0);

    await controller.outage(false);
    await expect(shell.goldLine('outage')).toHaveCount(0);
    for (const each of [other, late]) await expect(each.goldBadge('outage')).toHaveCount(0);
  });

  test('is read again when the stream comes back up, showing an outage that began while it was down', { tag: '@live' }, async ({
    page,
    people,
    shell,
    outage,
    controller,
    deploymentSse,
  }) => {
    // The backend reads the controller answering at its fleet stream's reconnect, whose backoff
    // grows while the outage holds.
    test.setTimeout(90_000);
    await people.signIn();
    await page.clock.install();
    await shell.open('/profile');
    await deploymentSse.ensureConnected();
    await waitForUiState(page, 'shell.conditions', 'ready');
    await expect(shell.goldBadge('outage')).toHaveCount(0);

    // The stream goes down and stays down, each attempt to open it again failing: the page says so
    // under its tint three seconds later (F149), over which its clock is moved on.
    await outage.drop();
    await expect.poll(async () => (await deploymentSse.getStatus()).isConnected).toBe(false);
    await page.clock.runFor(4_000);
    await expect(shell.connection).toBeVisible();
    expect((await deploymentSse.getStatus()).isConnected).toBe(false);

    // The outage turns on while it is down: the browser does not hear it.
    await controller.outage(true);
    await expect(shell.goldBadge('outage')).toHaveCount(0);

    await outage.end();
    await deploymentSse.connect();
    await expect(shell.goldBadge('outage')).toHaveText(BADGE);

    await controller.outage(false);
    await expect(shell.goldBadge('outage')).toHaveCount(0);
  });
});
