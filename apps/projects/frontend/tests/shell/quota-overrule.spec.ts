/**
 * The week's halt's overrule on the gold bar (F135.2, F135.7; UC *The gold bar*): made from the
 * halt's badge's popover, on a phone from the flyout of its line (R26), it lifts the halt and lets
 * the held work go on, on every open page, and a toast says what it did. One at a time, as the halt
 * offers it: under the second limit the allowance, its target the share plus 5% and at most the
 * second limit; at it, run-out. The allowance ends at its target, and the halt holds there again. A
 * browser that missed the reading that changed the offer is refused, with the reason. The reading is
 * the fake controller's, on the backend's fleet stream. How the popover opens, what it holds and what
 * closes it are src/components/shell/week-overrule.browser.test.tsx's.
 */

import type { Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { createDeploymentSseHelper } from '../support/helpers/deployment-sse';
import { ShellPage } from '../support/page-objects/shell-page';

const PHONE = { width: 390, height: 844 };
const CLOCK = String.raw`\d\d:\d\d`;

const WEEK_BADGE = new RegExp(`^Halted at the week’s limit since ${CLOCK}$`);
const weekLine = (percent: number) =>
  new RegExp(
    `^Work items have been halted at the week’s usage limit since ${CLOCK}\\. ${percent}% of the week’s quota is used\\. `,
  );
const goOnTo = (percent: number) => `Work items go on until ${percent}% of the week’s quota is used.`;
const RUN_OUT = 'Work items go on until the week’s quota runs out.';

/** A browser of the same person's beside the spec's, open at `path` with its stream up. */
async function openAnother(page: Page, path: string): Promise<ShellPage> {
  const other = await page.context().newPage();
  const shell = new ShellPage(other);
  await other.goto(path);
  await expect(shell.user).toBeVisible();
  await createDeploymentSseHelper(other).ensureConnected();
  return shell;
}

test.describe('The week’s overrule', () => {
  test('from the halt’s badge lets the held work go on to the allowance’s target, where the halt holds again; at the second limit, on a phone, runs the quota out from the flyout of the halt’s line', { tag: ['@core', '@live'] }, async ({
    page,
    people,
    projects,
    controller,
    timeline,
    shell,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Overrule'), members: [me.handle!] });
    await controller.usage({ seven_day: 0.92, five_hour: 0.1 });
    const work = await projects.startWork(project, { title: 'Surveying the stylesheets', brief: 'Survey the stylesheets.', cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('held');
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const other = await openAnother(page, '/projects/draft-new');
    const item = timeline.item(work).work;
    const badge = shell.goldBadge('week_halt');
    const button = shell.goldOverrule(shell.goldPopover);
    const toast = (text: string) => page.getByTestId('app-shell.toast.item').getByText(text, { exact: true });

    await expect(badge).toHaveText(WEEK_BADGE);
    await expect(item.cue).toHaveText('Halted at the week’s limit');

    await badge.click();
    await expect(button).toHaveText('Go on to 97%');
    await button.click();
    await expect(toast(goOnTo(97))).toBeVisible();
    await expect(badge).toHaveCount(0);
    await expect(other.goldBadge('week_halt')).toHaveCount(0);
    await expect(item.running).toBeVisible();

    // A reading at its target ends it: the halt holds again, the allowance now up to the second limit.
    await controller.usage({ seven_day: 0.97, five_hour: 0.1 });
    await expect(badge).toHaveText(WEEK_BADGE);
    await expect(other.goldBadge('week_halt')).toHaveText(WEEK_BADGE);
    await badge.click();
    await expect(shell.goldText(shell.goldPopover)).toHaveText(weekLine(97));
    await expect(button).toHaveText('Go on to 98%');

    // At the second limit the quota is run out, here on a phone, from the flyout of the halt's line.
    await controller.usage({ seven_day: 0.98, five_hour: 0.1 });
    await page.setViewportSize(PHONE);
    await shell.goldLine('week_halt').click();
    await expect(shell.goldOverrule(shell.goldFlyout)).toHaveText('Run it out');
    await shell.goldOverrule(shell.goldFlyout).click();
    await expect(toast(RUN_OUT)).toBeVisible();
    await expect(shell.goldLine('week_halt')).toHaveCount(0);
    await expect(other.goldBadge('week_halt')).toHaveCount(0);
  });

  test('is refused, with the reason, where the browser missed the reading that changed the offer', { tag: '@wire' }, async ({
    people,
    controller,
    conditions,
    shell,
    outage,
    deploymentSse,
    toastHelper,
  }) => {
    await people.signIn();
    await controller.usage({ seven_day: 0.92, five_hour: 0.1 });
    await shell.open();
    await deploymentSse.ensureConnected();
    await expect(shell.goldBadge('week_halt')).toHaveText(WEEK_BADGE);

    // The stream goes down and stays down, each attempt to open it again failing. The page lies
    // under its tint (F149), which takes every press: the spec's presses go to the buttons under
    // it, as presses on their way when the stream went.
    await outage.drop();
    await expect(shell.connection).toBeVisible();

    // The week reaches the second limit, where run-out is offered: the browser does not hear it.
    await controller.usage({ seven_day: 0.98, five_hour: 0.1 });
    await expect.poll(async () => (await conditions.read()).find((condition) => condition.code === 'week_halt')?.offer).toBe('run_out');
    await shell.goldBadge('week_halt').dispatchEvent('click');
    await expect(shell.goldOverrule(shell.goldPopover)).toHaveText('Go on to 97%');

    await shell.goldOverrule(shell.goldPopover).dispatchEvent('click');
    // The click closes the popover, whatever the answer: before the toast, whose dismissal is a
    // press outside it.
    await expect(shell.goldPopover).toHaveCount(0);
    await toastHelper.expectErrorToast(
      "Cannot add the week's allowance because the week's share is at the second limit, where only run-out is offered",
    );
    await expect(shell.goldBadge('week_halt')).toBeVisible();
  });
});
