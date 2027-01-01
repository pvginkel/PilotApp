/**
 * The usage ring (F196): the week's share of the subscription's quota, off a phone in the top bar and
 * on a phone in the home's head alone. It moves with each poll and each overrule on every open page,
 * with no reload, and a page whose stream was down has it right once it is back. The readings are the
 * fake controller's, on the backend's fleet stream. How it is drawn is pilot-agents-ui's, whose it is, in
 * its usage-ring.browser.test.tsx, and where it stands in either head this app's
 * src/components/shell/usage-ring.browser.test.tsx's. That there is none before the app is open is
 * tests/people/handle-step.spec.ts's, and what its popover holds `usage-popover.spec.ts`'s.
 */

import type { Page } from '@playwright/test';
import { expect, test } from '../support/fixtures';
import { makeUnique, waitForUiState } from '../support/helpers';
import { createDeploymentSseHelper } from '../support/helpers/deployment-sse';
import { waitForSseEvent } from '../support/helpers/test-events';
import { ShellPage } from '../support/page-objects/shell-page';
import { UsagePage } from '../support/page-objects/usage-page';
import { projectAddress } from '../support/projects';

const PHONE = { width: 390, height: 844 };
const named = (percent: number) => `The week’s usage: ${percent}% of the quota`;

/** A page of the same person's beside the spec's, open at `path` with its stream up. */
async function openAnother(page: Page, path: string): Promise<UsagePage> {
  const other = await page.context().newPage();
  await other.goto(path);
  await expect(new ShellPage(other).user).toBeVisible();
  await createDeploymentSseHelper(other).ensureConnected();
  return new UsagePage(other);
}

/** The names the ring has had since the call, each change of them in order. */
async function ringNames(page: Page): Promise<() => Promise<string[]>> {
  await page.evaluate(() => {
    const names: string[] = [];
    (window as unknown as { ringNames: string[] }).ringNames = names;
    const look = () => {
      const name = document.querySelector('[data-testid="shell.usage"]')?.getAttribute('aria-label');
      if (name && name !== names.at(-1)) names.push(name);
    };
    new MutationObserver(look).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['aria-label'] });
  });
  return () => page.evaluate(() => (window as unknown as { ringNames: string[] }).ringNames);
}

test.describe('The usage ring', () => {
  test('moves with each poll and each overrule on every open page, with no reload', { tag: ['@core', '@live'] }, async ({ page, people, controller, shell, usage, deploymentSse }) => {
    await people.signIn();
    await controller.usage({ seven_day: 0.74, five_hour: 0.1 });
    await shell.open('/profile');
    await deploymentSse.ensureConnected();
    const other = await openAnother(page, '/projects/dashboard');
    for (const each of [usage, other]) {
      await expect(each.ring).toHaveAccessibleName(named(74));
      expect(await each.notchAt()).toBe(90);
    }

    await controller.usage({ seven_day: 0.9, five_hour: 0.1 });
    for (const each of [usage, other]) {
      await expect(each.ring).toHaveAccessibleName(named(90));
      expect(await each.filled()).toBeCloseTo(90, 5);
      expect(await each.notchAt()).toBe(90);
    }

    // The allowance moves the notch to its target, though the share stands.
    await shell.goldBadge('week_halt').click();
    await shell.goldOverrule(shell.goldPopover).click();
    for (const each of [usage, other]) {
      await expect.poll(() => each.notchAt()).toBe(95);
      await expect(each.ring).toHaveAccessibleName(named(90));
    }
  });

  test('stands on a phone in the home’s head alone', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    projectList,
    projectHead,
    controller,
    shell,
    usage,
  }) => {
    await page.setViewportSize(PHONE);
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Ring'), members: [me.handle!] });
    await controller.usage({ seven_day: 0.8, five_hour: 0.1 });
    await shell.open();

    await expect(shell.homeHead.getByTestId('shell.usage')).toHaveAccessibleName(named(80));

    // In no other view's: a project's, the profile page, the list's own views, and Chat over the home.
    await shell.open(projectAddress(project));
    await expect(projectHead.name).toBeVisible();
    await expect(usage.ring).toHaveCount(0);
    await shell.open('/profile');
    await expect(shell.homeButton).toBeVisible();
    await expect(usage.ring).toHaveCount(0);
    await shell.open();
    await projectList.row('archived').root.click();
    await expect(projectList.view('archived').root).toBeVisible();
    await expect(usage.ring).toHaveCount(0);
    await projectList.view('archived').back.click();
    await expect(usage.ring).toBeVisible();
    await shell.homeChatTab.click();
    await expect(shell.homeChatTab).toHaveAttribute('aria-selected', 'true');
    await expect(usage.ring).toBeHidden();
  });

  test('hears the usage move on a phone while another screen shows, and stands at the new figure from the moment the home is back', { tag: '@live' }, async ({ page, people, controller, shell, usage, deploymentSse }) => {
    await page.setViewportSize(PHONE);
    await people.signIn();
    await controller.usage({ seven_day: 0.3, five_hour: 0.1 });
    await shell.open();
    await deploymentSse.ensureConnected();
    await expect(usage.ring).toHaveAccessibleName(named(30));

    await shell.user.click();
    await shell.profileItem.click();
    await expect(usage.ring).toHaveCount(0);
    const heard = waitForSseEvent(page, {
      streamId: 'usage_changed',
      phase: 'message',
      event: 'usage_changed',
      matcher: ({ data }) => (data as { share: number | null }).share === 0.6,
    });
    await controller.usage({ seven_day: 0.6, five_hour: 0.1 });
    await heard;

    const names = await ringNames(page);
    await shell.homeButton.click();
    await expect(usage.ring).toHaveAccessibleName(named(60));
    expect(await names()).toEqual([named(60)]);
  });

  test('is read again when the stream comes back up, showing what moved while it was down', { tag: '@live' }, async ({ page, people, controller, shell, usage, outage, deploymentSse }) => {
    await people.signIn();
    await controller.usage({ seven_day: 0.3, five_hour: 0.1 });
    await shell.open('/profile');
    await deploymentSse.ensureConnected();
    await waitForUiState(page, 'shell.usage', 'ready');
    await expect(usage.ring).toHaveAccessibleName(named(30));

    await outage.drop();
    await expect(shell.connection).toBeVisible();
    await controller.usage({ seven_day: 0.77, five_hour: 0.1 });
    await expect(usage.ring).toHaveAccessibleName(named(30));

    await outage.end();
    await deploymentSse.connect();
    await expect(usage.ring).toHaveAccessibleName(named(77));
  });
});
