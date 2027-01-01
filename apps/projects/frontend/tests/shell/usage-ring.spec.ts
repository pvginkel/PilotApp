/**
 * The usage ring (F196): the week's share of the subscription's quota, in the shell's page, off a phone in
 * the top bar and on a phone in the bar over the home alone. It moves with each poll and each overrule on
 * every open page, with no reload, and a page whose stream was down has it right once it is back. The
 * readings are the fake controller's, on the backend's fleet stream. How it is drawn is pilot-agents-ui's,
 * whose it is, in its usage-ring.browser.test.tsx, and where it stands in either bar Core's
 * src/exceptions/usage-ring.browser.test.tsx's. That there is none before a person has a handle is Core's
 * tests/people/handle-step.spec.ts's, and what its popover holds `usage-popover.spec.ts`'s.
 */

import type { Page } from '@playwright/test';
import { hearCore } from '../support/core-events';
import { expect, test } from '../support/fixtures';
import { topPage } from '../support/framed-page';
import { makeUnique } from '../support/helpers';
import { UsagePage } from '../support/page-objects/usage-page';
import { projectAddress } from '../support/projects';

const PHONE = { width: 390, height: 844 };
const named = (percent: number) => `The week’s usage: ${percent}% of the quota`;

/** A page of the same person's beside the spec's, open at `path`. */
async function openAnother(page: Page, path: string): Promise<UsagePage> {
  const other = await page.context().newPage();
  await other.goto(path);
  return new UsagePage(other);
}

/** The names the ring has had since the call, each change of them in order. */
async function ringNames(appPage: Page): Promise<() => Promise<string[]>> {
  const page = topPage(appPage);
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
  test('moves with each poll and each overrule on every open page, with no reload', { tag: ['@core', '@live'] }, async ({ page, people, controller, shell, around, usage }) => {
    await people.signIn();
    await controller.usage({ seven_day: 0.74, five_hour: 0.1 });
    await shell.open();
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
    await around.goldBadge('week_halt').click();
    await around.goldOverrule(around.goldPopover).click();
    for (const each of [usage, other]) {
      await expect.poll(() => each.notchAt()).toBe(95);
      await expect(each.ring).toHaveAccessibleName(named(90));
    }
  });

  test('stands on a phone in the bar over the home alone', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    projectList,
    projectHead,
    controller,
    shell,
    around,
    usage,
  }) => {
    await page.setViewportSize(PHONE);
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Ring'), members: [me.handle!] });
    await controller.usage({ seven_day: 0.8, five_hour: 0.1 });
    await shell.open();

    await expect(around.homeHead.getByTestId('shell.usage')).toHaveAccessibleName(named(80));

    // In no other view's: a project's, the list's own views, and Chat over the home.
    await shell.open(projectAddress(project));
    await expect(projectHead.name).toBeVisible();
    await expect(usage.ring).toHaveCount(0);
    await shell.open();
    await projectList.row('archived').root.click();
    await expect(projectList.view('archived').root).toBeVisible();
    await expect(usage.ring).toHaveCount(0);
    await projectList.view('archived').back.click();
    await expect(usage.ring).toBeVisible();
    await around.chatTab.click();
    await expect(around.chatTab).toHaveAttribute('aria-selected', 'true');
    await expect(usage.ring).toBeHidden();
  });

  test('hears the usage move on a phone while another screen shows, and stands at the new figure from the moment the home is back', { tag: '@live' }, async ({ page, people, controller, projectList, shell, usage }) => {
    await page.setViewportSize(PHONE);
    await people.signIn();
    await controller.usage({ seven_day: 0.3, five_hour: 0.1 });
    const heard = await hearCore(page);
    await shell.open();
    await expect(usage.ring).toHaveAccessibleName(named(30));

    await projectList.row('archived').root.click();
    await expect(projectList.view('archived').root).toBeVisible();
    await expect(usage.ring).toHaveCount(0);
    await controller.usage({ seven_day: 0.6, five_hour: 0.1 });
    await heard('projects/usage', (data) => (data as { share: number | null }).share === 0.6);

    const names = await ringNames(page);
    await projectList.view('archived').back.click();
    await expect(usage.ring).toHaveAccessibleName(named(60));
    expect(await names()).toEqual([named(60)]);
  });

  test('is read again when the stream comes back up, showing what moved while it was down', { tag: '@live' }, async ({ page, people, controller, shell, usage, outage }) => {
    await people.signIn();
    await controller.usage({ seven_day: 0.3, five_hour: 0.1 });
    await shell.open();
    await expect(usage.ring).toHaveAccessibleName(named(30));

    await outage.dropAround();
    await expect(topPage(page).getByTestId('shell.connection')).toBeVisible();
    await controller.usage({ seven_day: 0.77, five_hour: 0.1 });
    await expect(usage.ring).toHaveAccessibleName(named(30));

    await outage.end();
    await expect(usage.ring).toHaveAccessibleName(named(77));
  });
});
