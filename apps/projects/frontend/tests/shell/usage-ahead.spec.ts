/**
 * What may be pre-approved for the week's next halt, at the foot of the usage ring's popover
 * (F196.5, F135.11): the week's next extension and running the quota out, in the words of the gold
 * bar's overrule, under a heading that names the halt. The one given is drawn as given, a press on
 * it takes it back, and a press on the other gives that one in its place, on every person's page; the
 * popover stays open and no toast shows. A press is the page's one that writes (pilot-ui's use-press.ts), and does
 * nothing while another waits. The ring is Agents', and in pilot-agents-ui's own tests are how the two are
 * drawn, given or not, that nothing moves at a press (usage-ahead-given.browser.test.tsx), how a press's wait
 * is drawn, running it out alone at the second limit (usage-ahead.browser.test.tsx), and that there is no
 * section where nothing may be given (usage-popover.browser.test.tsx); where that is, is the backend's
 * suite's. A press asks for what its button shows, and is refused once that came or moved. At its halt the
 * one given takes hold in the halt's place, the gold bar silent. The readings are the fake controller's, on
 * the backend's fleet stream.
 */

import type { Browser, Locator, Page } from '@playwright/test';
import { expect, test } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { AuthFactory } from '../support/helpers/auth-factory';
import { createDeploymentSseHelper } from '../support/helpers/deployment-sse';
import { holdAnswers } from '../support/network';
import { ShellPage } from '../support/page-objects/shell-page';
import { UsagePage } from '../support/page-objects/usage-page';
import { People } from '../support/people';
import { projectAddress } from '../support/projects';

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
  await new People(page, new AuthFactory(frontendUrl, page), backendUrl, frontendUrl).signIn();
  return { ...(await opened(page, '/profile')), close: () => context.close() };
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
  test('gives the next extension or running the quota out, each in the other’s place, and takes it back, on every person’s page, with no toast; its press still waits in the popover closed and opened again', { tag: ['@core', '@live'] }, async ({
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
    };
    await stands(null, 90);
    await usage.extension.click();
    await stands('extension', 95);
    await other.usage.runOut.click();
    await stands('runOut', null);
    await usage.runOut.click();
    await stands(null, 90);

    for (const each of [page, other.page]) await expect(each.getByTestId('app-shell.toast.item')).toHaveCount(0);
    await other.close();

    // A press on its way, its answer held, still waits in the popover closed and opened again: by the
    // keyboard, since past eight seconds the connection's tint lies over the page and takes every click.
    const land = await holdAnswers(page, '/api/projects/ui/quota-overrules');
    await usage.extension.click();
    await page.keyboard.press('Escape');
    await expect(usage.popover).toHaveCount(0);
    await usage.ring.press('Enter');
    await expect(usage.extension).toBeDisabled();
    await land();
    await expect(usage.extension).toBeEnabled();
    await expectGiven(usage.extension, true);
  });

  test('does nothing at a press while another press of the page waits, one in the project’s head or the one on the other of the two', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    projectHead,
    controller,
    shell,
    usage,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Ahead'), members: [me.handle!] });
    await controller.usage({ seven_day: 0.62, five_hour: 0.1 });
    await shell.open(projectAddress(project));
    await deploymentSse.ensureConnected();
    const asked: unknown[] = [];
    page.on('request', (request) => {
      if (new URL(request.url()).pathname.startsWith('/api/projects/ui/quota-overrules')) asked.push(request.postDataJSON());
    });

    // Auto pilot's flip, its answer held. From here on by the keyboard, since past eight seconds the
    // connection's tint lies over the page and takes every click.
    const flipped = await holdAnswers(page, `/api/projects/ui/projects/${project}/transitions`);
    await projectHead.autopilot.click();
    await expect(projectHead.autopilot).toHaveAttribute('aria-disabled', 'true');
    await usage.ring.press('Enter');
    for (const button of [usage.extension, usage.runOut]) {
      await button.press('Enter');
      await expect(button).toBeEnabled();
      await expectGiven(button, false);
    }
    await flipped();
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'true');
    await expect(projectHead.autopilot).not.toHaveAttribute('aria-disabled');

    // The one of the popover's two, and the other while that waits.
    const given = await holdAnswers(page, '/api/projects/ui/quota-overrules');
    await usage.runOut.press('Enter');
    await expect(usage.runOut).toBeDisabled();
    await usage.extension.press('Enter');
    await expect(usage.extension).toBeEnabled();
    await given();
    await expectGiven(usage.runOut, true);
    await expect(usage.runOut).toBeEnabled();
    await expectGiven(usage.extension, false);

    // No press before that one, nor the one while it waited, has asked the server for anything.
    expect(asked).toEqual([{ kind: 'run_out', ahead_of: 0.9 }]);
  });

  test('refuses a press whose halt came first, and one that takes back a pre-approval somebody else has replaced, with the reason, and then shows what is so', { tag: '@wire' }, async ({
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

  test('takes hold in the halt’s place as the week reaches it, with no gold badge and no line on a phone, and the next halt’s is offered in its turn', { tag: '@live' }, async ({ page, people, controller, conditions, usage }) => {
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
