/**
 * The usage ring (F196): the week's share of the subscription's quota, off a phone in the top bar
 * right before the avatar on every screen, and on a phone in the home's head alone; none before the
 * app is open. White, amber from 75% and red from 90%, its share its accessible name, no figure on
 * it, and empty while there is no share to show; a notch where the work will next stop. It moves
 * with each poll and each overrule on every open page, with no reload, and a page whose stream was
 * down has it right once it is back. The readings are the fake controller's, on the backend's fleet
 * stream. What its popover holds is `usage-popover.spec.ts`'s.
 */

import type { Locator, Page } from '@playwright/test';
import { cssColour } from '../support/contrast';
import { expect, test } from '../support/fixtures';
import { makeUnique, waitForUiState } from '../support/helpers';
import { createDeploymentSseHelper } from '../support/helpers/deployment-sse';
import { waitForSseEvent } from '../support/helpers/test-events';
import { ShellPage } from '../support/page-objects/shell-page';
import { UsagePage } from '../support/page-objects/usage-page';
import { projectAddress } from '../support/projects';
import { PHONE_ZOOM } from '../support/screen';
import { TICKS_MS } from '../support/store-update';
import { fromNow } from '../support/usage-answer';

const PHONE = { width: 390, height: 844 };
/** The ring's size, and its distance from the avatar, in the page's pixels. */
const SIZE = 30.7;
const GAP = 10;
const EMPTY = 'The week’s usage: no figure to show';
const named = (percent: number) => `The week’s usage: ${percent}% of the quota`;

/** The ring's colours: under 75%, from there and from 90%. */
const WHITE = '#fff';
const AMBER = 'hsl(36 95% 66%)';
const RED = 'hsl(359 92% 67%)';

/** The boxes of the ring and of the avatar after it. */
async function boxes(shell: ShellPage, usage: UsagePage) {
  const [ring, avatar] = await Promise.all([usage.ring, shell.user].map((locator) => locator.boundingBox()));
  return { ring: ring!, avatar: avatar! };
}

/** What a part of the ring is drawn in, as sRGB bytes, painted by the browser's own parser. */
async function strokeOf(part: Locator): Promise<number[]> {
  return part.evaluate((element) => {
    const paint = document.createElement('canvas').getContext('2d')!;
    paint.fillStyle = getComputedStyle(element).stroke;
    paint.fillRect(0, 0, 1, 1);
    return Array.from(paint.getImageData(0, 0, 1, 1).data).slice(0, 3);
  });
}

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
  test('takes amber from 75% and red from 90%, its notch where the work next stops, and moves with each poll and each overrule on every open page, with no reload', { tag: '@core' }, async ({
    page,
    people,
    controller,
    shell,
    usage,
    deploymentSse,
  }) => {
    await people.signIn();
    await controller.usage({ seven_day: 0.74, five_hour: 0.1 });
    await shell.open('/profile');
    await deploymentSse.ensureConnected();
    const other = await openAnother(page, '/#dash');

    // No figure on it and no tooltip; its share its accessible name.
    await expect(usage.ring).toHaveAccessibleName(named(74));
    await expect(usage.ring).toHaveText('');
    await expect(usage.ring).not.toHaveAttribute('title');

    for (const [share, colour] of [
      [0.74, WHITE],
      [0.75, AMBER],
      [0.89, AMBER],
      [0.9, RED],
    ] as const) {
      await controller.usage({ seven_day: share, five_hour: 0.1 });
      for (const each of [usage, other]) {
        await expect(each.ring).toHaveAccessibleName(named(share * 100));
        await expect(each.arc).toHaveCSS('stroke', await cssColour(page, colour));
        // The filled part's outline, its own colour a quarter black.
        const [fill, edge] = [await strokeOf(each.arc), await strokeOf(each.drawing.locator('.edge'))];
        for (const [channel, value] of edge.entries()) expect(Math.abs(value - fill[channel] * 0.75)).toBeLessThanOrEqual(1);
        expect(await each.filled()).toBeCloseTo(share * 100, 5);
        expect(await each.notchAt()).toBe(90);
      }
    }

    // The allowance moves the notch to its target, though the share stands.
    await shell.goldBadge('week_halt').click();
    await shell.goldOverrule(shell.goldPopover).click();
    for (const each of [usage, other]) {
      await expect.poll(() => each.notchAt()).toBe(95);
      await expect(each.ring).toHaveAccessibleName(named(90));
    }

    // At the second limit the quota is run out: the work stops nowhere, and the ring has no notch.
    await controller.usage({ seven_day: 0.98, five_hour: 0.1 });
    await expect.poll(() => usage.notchAt()).toBe(90);
    await shell.goldBadge('week_halt').click();
    await shell.goldOverrule(shell.goldPopover).click();
    for (const each of [usage, other]) {
      await expect(each.notch).toHaveCount(0);
      await expect(each.ring).toHaveAccessibleName(named(98));
    }
  });

  test('stands right before the avatar on every screen, at the desk’s and the narrow width, with every gold badge up, which give way before it', async ({
    page,
    people,
    controller,
    storeUpdate,
    shell,
    usage,
  }) => {
    // The fixture's restore waits for the backend to read the controller answering at its fleet
    // stream's reconnect, whose backoff grows while the outage holds.
    test.setTimeout(120_000);
    await people.signIn();
    await controller.usage({ seven_day: 0.92, five_hour: 0.8 });
    await storeUpdate.make();
    // The update stops the turns a spec before this one left running, which cannot end under the
    // outage, and its lift at the spec's end waits for them: the outage begins once it has reset.
    await storeUpdate.reset();
    await controller.outage(true);
    await shell.open('/profile');

    // Room for every badge's words; the desk's least; the narrow width's least.
    for (const width of [1920, 1200, 744]) {
      await page.setViewportSize({ width, height: 800 });
      for (const tab of [shell.projectsTab, shell.chatTab, shell.dashboardTab]) {
        await tab.click();
        await expect(tab).toHaveAttribute('aria-current', 'page');
        const at = `${await tab.getAttribute('title')} at ${width}px`;
        for (const code of ['outage', 'store_update', 'week_halt', 'five_hour_halt'] as const) {
          await expect(shell.goldBadge(code), `${code} on ${at}`).toBeVisible({ timeout: TICKS_MS });
        }
        await expect(usage.ring).toHaveAccessibleName(named(92));
        const { ring, avatar } = await boxes(shell, usage);
        expect(ring.width, at).toBeCloseTo(SIZE, 1);
        expect(ring.height, at).toBeCloseTo(SIZE, 1);
        expect(avatar.x - (ring.x + ring.width), at).toBeCloseTo(GAP, 1);
        expect(ring.y + ring.height / 2, at).toBeCloseTo(avatar.y + avatar.height / 2, 0);
        // The bar's last part ends where its padding starts: nothing ran past it.
        expect(avatar.x + avatar.width, at).toBeCloseTo(width - 20, 1);
        const badges = (await shell.goldBadges.boundingBox())!;
        expect(badges.x + badges.width, at).toBeLessThanOrEqual(ring.x);
        // Too short a bar takes the badges' words, never the ring.
        const words = await shell.goldBadges.getByTestId('shell.gold-badges.badge.words').first().boundingBox();
        expect(words!.width > 1, at).toBe(width === 1920);
      }
    }
  });

  test('stands on a phone in the home’s head alone, beside the avatar, in the top bar’s colours', async ({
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
    await expect(usage.arc).toHaveCSS('stroke', await cssColour(page, AMBER));
    await expect(usage.drawing.locator('.track')).toHaveCSS('stroke', 'rgba(255, 255, 255, 0.28)');
    await expect(usage.notch).toHaveCSS('stroke', await cssColour(page, 'hsl(var(--primary))'));
    const { ring, avatar } = await boxes(shell, usage);
    expect(ring.width).toBeCloseTo(SIZE * PHONE_ZOOM, 0);
    expect(avatar.x - (ring.x + ring.width)).toBeCloseTo(GAP * PHONE_ZOOM, 0);
    expect(ring.y + ring.height / 2).toBeCloseTo(avatar.y + avatar.height / 2, 0);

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

  test('hears the usage move on a phone while another screen shows, and stands at the new figure from the moment the home is back', async ({ page, people, controller, shell, usage, deploymentSse }) => {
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

  test('stands in neither head at a first sign-in, before the app is open', async ({ page, people, shell, usage, handleStep }) => {
    await people.firstSignIn({ name: 'Ada Example' });
    await shell.open();
    await expect(handleStep.root).toBeVisible();
    await expect(shell.user).toBeVisible();
    await expect(usage.ring).toHaveCount(0);

    await page.setViewportSize(PHONE);
    await expect(shell.homeHead).toBeVisible();
    await expect(usage.ring).toHaveCount(0);

    // The app opens at the handle's choice, the ring with it.
    await handleStep.field.fill(makeUnique('ringed', 6));
    await handleStep.choose.click();
    await expect(shell.homeHead.getByTestId('shell.usage')).toBeVisible();
  });

  test('keeps a stale reading’s figure until its week counts as reset, and is empty then, its name saying so', async ({ page, people, controller, shell, usage, deploymentSse }) => {
    await people.signIn();
    await controller.usage({ seven_day: 0.8, five_hour: 0.1 });
    await shell.open('/profile');
    await deploymentSse.ensureConnected();
    await expect(usage.ring).toHaveAccessibleName(named(80));

    await controller.usageStale();
    await usage.ring.click();
    await expect(usage.limitsHeading).toContainText('as of');
    await expect(usage.ring).toHaveAccessibleName(named(80));
    await page.keyboard.press('Escape');

    // The week's reset well behind it: a fresh reading's share stands all the same, a stale one's
    // no longer. It lies before the running quota week, which it leaves as it is.
    await controller.usage({ seven_day: 0.7, five_hour: 0.1 }, { weekResetsAt: fromNow(-8 * 24 * 60 * 60_000) });
    await expect(usage.ring).toHaveAccessibleName(named(70));
    await controller.usageStale();
    await expect(usage.ring).toHaveAccessibleName(EMPTY);
    await expect(usage.arc).toHaveCount(0);
    await expect(usage.drawing.locator('.edge')).toHaveCount(0);
    await expect(usage.drawing.locator('.track')).toBeVisible();
  });

  test('is read again when the stream comes back up, showing what moved while it was down', async ({ page, people, controller, shell, usage, outage, deploymentSse }) => {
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
