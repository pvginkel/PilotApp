/**
 * What may be pre-approved for the week's next halt, at the foot of the usage ring's popover
 * (F196.5, F135.11): the week's next extension and running the quota out, in the words of the gold
 * bar's overrule, under a heading that names the halt. The one given is drawn as given, a press on
 * it takes it back, and a press on the other gives that one in its place; nothing moves at a press,
 * the popover stays open and no toast shows. At the second limit running it out is alone, in its
 * own half; and there is no section where nothing may be given. A press asks for what its button
 * shows, and is refused once that came or moved. At its halt the one given takes hold in the halt's
 * place, the gold bar silent. The readings are the fake controller's, on the backend's fleet stream.
 */

import type { Browser, Locator, Page } from '@playwright/test';
import type { FormTestEvent } from '@/lib/test/test-events';
import { expect, test } from '../support/fixtures';
import { waitTestEvent } from '../support/helpers';
import { AuthFactory } from '../support/helpers/auth-factory';
import { createDeploymentSseHelper } from '../support/helpers/deployment-sse';
import { slowNetwork } from '../support/network';
import { ShellPage } from '../support/page-objects/shell-page';
import { UsagePage } from '../support/page-objects/usage-page';
import { People } from '../support/people';
import { fromNow } from '../support/usage-answer';

const PHONE = { width: 390, height: 844 };

/** A page beside the spec's, open at `path` with its stream up and the ring's popover open. */
async function opened(page: Page, path: string): Promise<{ page: Page; shell: ShellPage; usage: UsagePage }> {
  const shell = new ShellPage(page);
  const usage = new UsagePage(page);
  await page.goto(path);
  await expect(shell.user).toBeVisible();
  await createDeploymentSseHelper(page).ensureConnected();
  await usage.ring.click();
  await expect(usage.popover).toBeVisible();
  return { page, shell, usage };
}

/** Another person, in a browser of their own. */
async function anotherPerson(browser: Browser, frontendUrl: string, backendUrl: string) {
  const context = await browser.newContext({ baseURL: frontendUrl });
  const page = await context.newPage();
  await new People(page, new AuthFactory(frontendUrl, page), backendUrl).signIn();
  return { ...(await opened(page, '/profile')), close: () => context.close() };
}

/** Where each part stands, to the hundredth of a pixel. */
async function places(...parts: Locator[]): Promise<number[][]> {
  const boxes = await Promise.all(parts.map((part) => part.boundingBox()));
  return boxes.map((box) => [box!.x, box!.y, box!.width, box!.height].map((length) => Math.round(length * 100) / 100));
}

/** Whether a button is drawn as given: pressed, in the muted primary, its check before its label. */
async function expectGiven(button: Locator, given: boolean): Promise<void> {
  await expect(button).toHaveAttribute('aria-pressed', String(given));
  await expect(button).toHaveClass(given ? /\bbtn-soft\b/ : /^btn btn-sm$/);
  await expect(button.locator('.lucide-check')).toHaveCount(given ? 1 : 0);
}

/** Records every badge of the gold bar and every line of a phone's the page draws from the call on; the returned call reads their conditions. */
async function goldSeen(page: Page): Promise<() => Promise<string[]>> {
  await page.evaluate(() => {
    const seen: string[] = [];
    (window as unknown as { goldSeen: string[] }).goldSeen = seen;
    const look = () => {
      const golds = document.querySelectorAll('[data-testid="shell.gold-badges.badge"], [data-testid="shell.gold-bar.line"]');
      golds.forEach((gold) => seen.push(gold.getAttribute('data-condition')!));
    };
    look();
    new MutationObserver(look).observe(document.body, { subtree: true, childList: true });
  });
  return () => page.evaluate(() => (window as unknown as { goldSeen: string[] }).goldSeen);
}

test.describe('The week’s next halt, pre-approved from the usage ring', () => {
  test('gives the next extension or running the quota out, takes each back and gives each in the other’s place, on every person’s page, nothing moving and no toast', { tag: '@core' }, async ({
    page,
    browser,
    frontendUrl,
    backendUrl,
    people,
    controller,
    usage,
  }) => {
    await people.signIn();
    await controller.usage({ seven_day: 0.62, five_hour: 0.1 });
    await opened(page, '/profile');
    const other = await anotherPerson(browser, frontendUrl, backendUrl);
    const parts = [usage.popover, usage.aheadHeading, usage.extension, usage.extension.getByText('Go on to 95%'), usage.runOut, usage.runOut.getByText('Run it out')];

    await expect(usage.aheadHeading).toHaveText('When the week reaches 90%');
    await expect(usage.aheadSection.getByRole('group')).toHaveAccessibleName('When the week reaches 90%');
    await expect(usage.extension).toHaveText('Go on to 95%');
    await expect(usage.runOut).toHaveText('Run it out');
    const at = await places(...parts);
    const [, , [left, top, width], , [right, beside, same]] = at;
    expect([beside, same]).toEqual([top, width]);
    expect(right).toBeCloseTo(left + width + 8, 1);
    // A press starts no work: neither carries Pilot's mark (F59.3).
    await expect(usage.aheadSection.locator('.job-glyph')).toHaveCount(0);

    // Each press by one of them, both pages showing what is given and the ring's notch with it.
    const stands = async (given: 'extension' | 'runOut' | null, notch: number | null) => {
      for (const each of [usage, other.usage]) {
        await expectGiven(each.extension, given === 'extension');
        await expectGiven(each.runOut, given === 'runOut');
        await expect(each.extension).toBeEnabled();
        await expect(each.runOut).toBeEnabled();
        await expect.poll(() => each.notchAt()).toBe(notch);
        await expect(each.popover).toBeVisible();
      }
      expect(await places(...parts)).toEqual(at);
    };
    await stands(null, 90);
    await usage.extension.click();
    await stands('extension', 95);
    await other.usage.runOut.click();
    await stands('runOut', null);
    await usage.extension.click();
    await stands('extension', 95);
    await other.usage.extension.click();
    await stands(null, 90);
    await usage.runOut.click();
    await stands('runOut', null);
    await usage.runOut.click();
    await stands(null, 90);

    for (const each of [page, other.page]) await expect(each.getByTestId('app-shell.toast.item')).toHaveCount(0);
    await other.close();
  });

  test('is disabled as its press waits, the spinner in the check’s place, another press doing nothing meanwhile, also in the popover closed and opened again, and has the keyboard’s focus back once it lands', async ({
    page,
    people,
    controller,
    conditions,
    usage,
  }) => {
    await people.signIn();
    await controller.usage({ seven_day: 0.62, five_hour: 0.1 });
    await opened(page, '/profile');
    await usage.extension.click();
    await expectGiven(usage.extension, true);
    await expect(usage.extension).toBeEnabled();
    const parts = [usage.popover, usage.extension, usage.extension.getByText('Go on to 95%'), usage.runOut];
    const at = await places(...parts);

    const restore = await slowNetwork(page, 2_000);
    const landed = waitTestEvent<FormTestEvent>(page, 'form', (event) => event.formId === 'shell.usage.take-back' && event.phase === 'success');
    await usage.extension.press('Enter');
    await expect(usage.extension).toBeDisabled();
    const spinner = usage.extension.locator('.spinner');
    await expect(spinner).toBeVisible();
    await expect(usage.extension.locator('.lucide-check')).toHaveCount(0);
    expect(await places(...parts)).toEqual(at);
    // As it is laid out: the box of an icon that turns is another at each moment.
    const laidOut = (icon: Locator) => icon.evaluate((svg) => [getComputedStyle(svg).right, getComputedStyle(svg).top, getComputedStyle(svg).width]);
    const turning = await laidOut(spinner);

    // One press that writes at a time: the other button's does nothing.
    await expect(usage.runOut).toBeEnabled();
    await usage.runOut.click();
    await page.keyboard.press('Escape');
    await expect(usage.popover).toHaveCount(0);
    await usage.ring.click();
    await expect(usage.extension).toBeDisabled();
    await expect(spinner).toBeVisible();
    await restore();
    await landed;
    await expect(usage.extension).toBeEnabled();
    await expectGiven(usage.extension, false);
    await expectGiven(usage.runOut, false);
    expect((await conditions.usage()).ahead!.given).toBeNull();

    // By the keyboard, there and back, the focus on the button pressed.
    await usage.extension.press('Enter');
    await expectGiven(usage.extension, true);
    await expect(usage.extension).toBeFocused();
    expect(await laidOut(usage.extension.locator('.lucide-check'))).toEqual(turning);
    await page.keyboard.press('Enter');
    await expectGiven(usage.extension, false);
    await expect(usage.extension).toBeFocused();
  });

  test('is running the quota out alone where the next halt is at the second limit, in its own half, where it stood', async ({ people, controller, shell, usage, deploymentSse }) => {
    await people.signIn();
    await controller.usage({ seven_day: 0.62, five_hour: 0.1 });
    await shell.open('/profile');
    await deploymentSse.ensureConnected();
    await usage.ring.click();
    await expect(usage.runOut).toBeVisible();
    const [[x, , width, height]] = await places(usage.runOut);
    await usage.ring.click();

    // The halt at 93%, and its extension to the second limit, behind which one waits too.
    await controller.usage({ seven_day: 0.93, five_hour: 0.1 });
    await shell.goldBadge('week_halt').click();
    await shell.goldOverrule(shell.goldPopover).click();
    await expect(shell.goldBadge('week_halt')).toHaveCount(0);
    await usage.ring.click();
    await expect(usage.aheadHeading).toHaveText('When the week reaches 98%');
    await expect(usage.extension).toHaveCount(0);
    const [alone] = await places(usage.runOut);
    expect([alone[0], alone[2], alone[3]]).toEqual([x, width, height]);

    expect(await usage.notchAt()).toBe(98);
    await usage.runOut.click();
    await expectGiven(usage.runOut, true);
    await expect(usage.notch).toHaveCount(0);
    expect(await places(usage.runOut)).toEqual([alone]);
    await usage.runOut.click();
    await expectGiven(usage.runOut, false);
    await expect.poll(() => usage.notchAt()).toBe(98);
  });

  test('has no section while the week’s halt holds, while the quota is being run out, and once a stale reading’s week counts as reset', async ({ page, people, controller, shell, usage }) => {
    await people.signIn();
    await controller.usage({ seven_day: 0.89, five_hour: 0.1 });
    await opened(page, '/profile');
    await expect(usage.aheadSection).toBeVisible();

    // The halt comes, with nothing given: the gold bar's overrule is the one there.
    await controller.usage({ seven_day: 0.98, five_hour: 0.1 });
    await expect(usage.aheadSection).toHaveCount(0);
    await expect(usage.limits).not.toHaveCount(0);
    await page.keyboard.press('Escape');
    await shell.goldBadge('week_halt').click();
    await expect(shell.goldOverrule(shell.goldPopover)).toHaveText('Run it out');
    await shell.goldOverrule(shell.goldPopover).click();
    await expect(shell.goldBadge('week_halt')).toHaveCount(0);
    await usage.ring.click();
    await expect(usage.notch).toHaveCount(0);
    await expect(usage.limits).not.toHaveCount(0);
    await expect(usage.aheadSection).toHaveCount(0);

    // The new week, its figures fresh and then stale, its reset well behind it.
    await controller.usage({ seven_day: 0.3, five_hour: 0.1 }, { weekResetsAt: fromNow(-8 * 24 * 60 * 60_000) });
    await expect(usage.aheadHeading).toHaveText('When the week reaches 90%');
    await controller.usageStale();
    await expect(usage.limitsHeading).toContainText('as of');
    await expect(usage.aheadSection).toHaveCount(0);
  });

  test('refuses a press whose halt came first, and one that takes back a pre-approval somebody else has replaced, with the reason, and then shows what is so', async ({
    page,
    browser,
    frontendUrl,
    backendUrl,
    people,
    controller,
    conditions,
    shell,
    usage,
    outage,
  }) => {
    await people.signIn();
    await controller.usage({ seven_day: 0.62, five_hour: 0.1 });
    const other = await anotherPerson(browser, frontendUrl, backendUrl);
    // Read and left standing: a press on a toast is one outside the popover, which closes it.
    const toast = (text: string) => page.getByTestId('app-shell.toast.item').getByText(text, { exact: true });
    await opened(page, '/profile');
    await usage.extension.click();
    await expectGiven(usage.extension, true);
    await expect(other.usage.extension).toHaveAttribute('aria-pressed', 'true');
    const first = (await conditions.usage()).ahead!.given!.id;

    // The page's stream goes down and stays down; the spec's presses go to the buttons under the
    // connection's tint, as presses on their way when the stream went. The other person takes the
    // extension back and gives it again: this page still draws the first one.
    await outage.drop();
    await expect(shell.connection).toBeVisible();
    await other.usage.extension.click();
    await expectGiven(other.usage.extension, false);
    await other.usage.extension.click();
    await expectGiven(other.usage.extension, true);
    const second = (await conditions.usage()).ahead!.given!.id;
    expect(second).not.toBe(first);
    await usage.extension.dispatchEvent('click');
    await expect(toast('Cannot take back the pre-approval because it waits no longer')).toBeVisible();
    await expect(usage.popover).toBeVisible();
    await expect(usage.extension).toBeEnabled();
    await expectGiven(usage.extension, true);
    expect((await conditions.usage()).ahead!.given!.id).toBe(second);

    // The page has read the second one: it takes that back.
    await usage.extension.dispatchEvent('click');
    await expectGiven(usage.extension, false);
    await other.close();

    // The halt comes, which the page does not hear: its press gives nothing, and the section goes.
    await controller.usage({ seven_day: 0.92, five_hour: 0.1 });
    await expect(usage.aheadHeading).toHaveText('When the week reaches 90%');
    await usage.extension.dispatchEvent('click');
    await expect(toast("Cannot pre-approve the week's allowance because the week's halt holds")).toBeVisible();
    await expect(usage.aheadSection).toHaveCount(0);
    await expect(usage.popover).toBeVisible();
    await expect(usage.ring).toHaveAccessibleName('The week’s usage: 92% of the quota');
    expect((await conditions.read()).map((condition) => condition.code)).toContain('week_halt');
  });

  test('takes hold in the halt’s place as the week reaches it, with no gold badge and no line on a phone, and the next halt’s is offered in its turn', async ({ page, people, controller, conditions, usage }) => {
    await people.signIn();
    await controller.usage({ seven_day: 0.89, five_hour: 0.1 });
    await opened(page, '/profile');
    const context = page.context();
    const phone = await context.newPage();
    await phone.setViewportSize(PHONE);
    const pocket = await opened(phone, '/');
    await expect(pocket.shell.homeHead).toBeVisible();
    await pocket.usage.extension.click();
    for (const each of [usage, pocket.usage]) await expectGiven(each.extension, true);
    const golds = [await goldSeen(page), await goldSeen(phone)];

    await controller.usage({ seven_day: 0.9, five_hour: 0.1 }, { weekLifted: true });
    for (const each of [usage, pocket.usage]) {
      await expect(each.ring).toHaveAccessibleName('The week’s usage: 90% of the quota');
      await expect(each.aheadHeading).toHaveText('When the week reaches 95%');
      await expect(each.extension).toHaveText('Go on to 98%');
      await expectGiven(each.extension, false);
      await expectGiven(each.runOut, false);
      expect(await each.notchAt()).toBe(95);
    }
    expect((await conditions.read()).map((condition) => condition.code)).not.toContain('week_halt');
    for (const gold of golds) expect(await gold()).toEqual([]);
    await phone.close();
  });
});
