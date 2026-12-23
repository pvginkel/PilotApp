/**
 * The gold bar (F125; UC *The gold bar*): with the controller unreachable, it shows in every open
 * browser, at once and with no reload. Off a phone it is a badge in the top bar, left-aligned after
 * Pilot's name and the screens' tabs, the buttons' corner radius, its full line its title, the light theme's gold in both
 * themes at 4.5:1 or better; on a phone, with no top bar, it is a line across the page's
 * top, in gold tokens of its own, light and dark, the home under it as every screen: the badge's words on
 * one line, without the time, cut where they do not fit, a tap opening a flyout with the
 * condition's whole line and the overrule it offers (R26). It goes when the controller answers again, and nothing dismisses it. The time it began carries its date once that is an
 * earlier day than the viewer's today (R9). A stream that comes back up reads it again, covering a
 * turn missed while it was down (design 2 §6.2). A controller that answers about one environment
 * turns nothing on (review O2). While the store's update holds, it shows Pilot updating its store
 * since the update was made, before the halts', and goes at its lift (F144.4).
 */

import type { Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { coloursOf, hue } from '../support/contrast';
import { makeUnique, waitForUiState } from '../support/helpers';
import { createDeploymentSseHelper } from '../support/helpers/deployment-sse';
import { PHONE_ZOOM } from '../support/screen';
import { ShellPage } from '../support/page-objects/shell-page';
import { TICKS_MS } from '../support/store-update';

const CLOCK = String.raw`\d\d:\d\d`;
const lineOf = (since: string) => new RegExp(String.raw`^The controller has been unreachable since ${since}\. Nothing starts until it answers\.$`);
const badgeOf = (since: string) => new RegExp(`^Controller unreachable since ${since}$`);
const LINE = lineOf(CLOCK);
const BADGE = badgeOf(CLOCK);
const updatingLine = (since: string) =>
  `Pilot is updating its store since ${since}. No chat answers and no job of Pilot’s starts until it is done; work items go on.`;
const PHONE = { width: 390, height: 844 };
const NARROW = { width: 280, height: 700 };
const WEEK_LINE = new RegExp(String.raw`^Work items have been halted at the week’s usage limit since ${CLOCK}\. 92% of the week’s quota is used\. .+ go on\.$`);
const FIVE_HOUR_LINE = new RegExp(
  String.raw`^Work items have been halted at the five-hour usage limit since ${CLOCK}\. 80% of the five-hour window’s quota is used\. .+ go on\.$`,
);

async function wideBoxes(shell: ShellPage) {
  const [top, screens, badge, side, centre] = await Promise.all(
    [shell.topBar, shell.screens, shell.goldBadge('outage'), shell.side, shell.centre].map((locator) => locator.boundingBox()),
  );
  return { top: top!, screens: screens!, badge: badge!, side: side!, centre: centre! };
}

/** A browser of the same person's beside the spec's, open at `path` with its stream up. */
async function openAnother(page: Page, path: string): Promise<ShellPage> {
  const other = await page.context().newPage();
  const shell = new ShellPage(other);
  await other.goto(path);
  await expect(shell.user).toBeVisible();
  await createDeploymentSseHelper(other).ensureConnected();
  return shell;
}

/** The buttons' corner radius, `--radius`, as the browser computes it. */
async function buttonRadius(page: Page): Promise<string> {
  return page.evaluate(() => {
    const probe = document.createElement('div');
    probe.style.borderRadius = 'var(--radius)';
    document.body.append(probe);
    const radius = getComputedStyle(probe).borderTopLeftRadius;
    probe.remove();
    return radius;
  });
}

test.describe('The gold bar', () => {
  test('shows the controller unreachable in every open browser, a badge in the top bar off a phone and a line on one, and goes when it answers', { tag: '@core' }, async ({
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
    for (const each of [shell, other]) {
      await expect(each.goldBadge('outage')).toHaveText(BADGE);
      await expect(each.goldBadge('outage')).toHaveAttribute('title', LINE);
    }

    // Off a phone: the badge in the top bar, left-aligned after Pilot's name, in the buttons'
    // corner radius; no line over the project list, which starts under the top bar.
    await expect(shell.goldBar).toHaveCount(0);
    const wide = await wideBoxes(shell);
    expect(wide.badge.x).toBeCloseTo(wide.screens.x + wide.screens.width + 16, 0);
    expect(wide.badge.y + wide.badge.height / 2).toBeCloseTo(wide.top.y + wide.top.height / 2, 0);
    expect(wide.side.y).toBeCloseTo(wide.top.y + wide.top.height, 0);
    expect(wide.centre.y).toBeCloseTo(wide.side.y, 0);
    await expect(shell.goldBadge('outage')).toHaveCSS('border-radius', await buttonRadius(page));

    // Nothing dismisses it.
    await expect(shell.goldBadges.getByRole('button')).toHaveCount(0);
    await shell.goldBadge('outage').click();
    await page.keyboard.press('Escape');
    await expect(shell.goldBadge('outage')).toBeVisible();

    // A browser opened while it holds reads it as it opens.
    const late = await openAnother(page, '/profile');
    await expect(late.goldBadge('outage')).toHaveText(BADGE);

    // The light theme's gold in both themes, at 4.5:1 or better.
    const badgeBackgrounds: string[] = [];
    for (const scheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await expect(page.locator('html')).toHaveAttribute('data-theme', scheme);
      const { ratio, background } = await coloursOf(shell.goldBadge('outage'));
      expect(ratio, `the badge's contrast in ${scheme}`).toBeGreaterThanOrEqual(4.5);
      badgeBackgrounds.push(background.join());
    }
    expect(new Set(badgeBackgrounds).size).toBe(1);

    // On a phone: no top bar and no badge, a line across the page's top with the badge's words,
    // the centre under it, the home's head included; its whole line in the flyout a tap opens.
    await page.setViewportSize(PHONE);
    await expect.poll(async () => (await shell.goldBar.boundingBox())?.width).toBe(PHONE.width);
    await expect(shell.topBar).toHaveCount(0);
    await expect(shell.goldBadges).toHaveCount(0);
    await expect(shell.goldLine('outage')).toHaveText('Controller unreachable');
    await shell.goldLine('outage').click();
    await expect(shell.goldText(shell.goldFlyout)).toHaveText(LINE);
    await expect(shell.goldFlyout.getByRole('button')).toHaveCount(0);
    await page.keyboard.press('Escape');
    await expect(shell.goldFlyout).toHaveCount(0);
    await expect(shell.goldLine('outage')).toBeVisible();
    const bar = (await shell.goldBar.boundingBox())!;
    const centre = (await shell.centre.boundingBox())!;
    expect(bar).toMatchObject({ x: 0, y: 0 });
    expect(centre.y).toBeCloseTo(bar.y + bar.height, 0);
    expect(centre.width).toBe(PHONE.width);
    await shell.homeButton.click();
    await expect(shell.home).toBeVisible();
    expect((await shell.homeHead.boundingBox())!.y).toBeCloseTo(bar.y + bar.height, 0);
    await expect(shell.goldLine('outage')).toBeInViewport();

    // The line's own gold, at 4.5:1 or better, in either theme; the light one the badge's.
    const lineBackgrounds: string[] = [];
    for (const scheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await expect(page.locator('html')).toHaveAttribute('data-theme', scheme);
      const { ratio, background } = await coloursOf(shell.goldLine('outage'));
      expect(ratio, `the gold bar's contrast in ${scheme}`).toBeGreaterThanOrEqual(4.5);
      expect(Math.abs(hue(background) - 44), `the gold bar's hue in ${scheme}`).toBeLessThan(5);
      lineBackgrounds.push(background.join());
    }
    expect(new Set(lineBackgrounds).size).toBe(2);
    expect(lineBackgrounds[0]).toBe(badgeBackgrounds[0]);

    await controller.outage(false);
    await expect(shell.goldLine('outage')).toHaveCount(0);
    for (const each of [other, late]) await expect(each.goldBadge('outage')).toHaveCount(0);
  });

  test('gives the date with the time it began once that is an earlier day, on the badge, its title and a phone’s flyout', async ({
    page,
    people,
    shell,
    controller,
    conditions,
    deploymentSse,
  }) => {
    // The fixture's restore waits for the backend to read the controller answering at its fleet
    // stream's reconnect, whose backoff grows while the outage holds.
    test.setTimeout(90_000);
    await people.signIn();
    await controller.outage(true);
    const [{ since }] = await conditions.read();

    // The page's clock runs from the moment the outage began: its today is the outage's day.
    await page.clock.install({ time: new Date(since) });
    await shell.open('/profile');
    await deploymentSse.ensureConnected();
    await expect(shell.goldBadge('outage')).toHaveText(BADGE);
    await expect(shell.goldBadge('outage')).toHaveAttribute('title', LINE);

    // The page left open past its midnight.
    const { toMidnight, dated } = await page.evaluate((at) => {
      const began = new Date(at);
      const midnight = new Date(began.getFullYear(), began.getMonth(), began.getDate() + 1);
      const day = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short' }).format(began);
      const clock = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit' }).format(began);
      return { toMidnight: midnight.getTime() - began.getTime(), dated: `${day}, ${clock}` };
    }, since);
    await page.clock.fastForward(toMidnight + 60_000);
    await expect(shell.goldBadge('outage')).toHaveText(badgeOf(dated));
    await expect(shell.goldBadge('outage')).toHaveAttribute('title', lineOf(dated));

    await page.setViewportSize(PHONE);
    await shell.goldLine('outage').click();
    await expect(shell.goldText(shell.goldFlyout)).toHaveText(lineOf(dated));

    // A page opened on a later day reads it dated as it opens.
    const later = await page.context().newPage();
    await later.clock.install({ time: new Date(Date.parse(since) + toMidnight + 60_000) });
    await later.goto('/profile');
    await expect(new ShellPage(later).goldBadge('outage')).toHaveText(badgeOf(dated));
  });

  test('is read again when the stream comes back up, showing an outage that began while it was down', async ({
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
    await shell.open('/profile');
    await deploymentSse.ensureConnected();
    await waitForUiState(page, 'shell.conditions', 'ready');
    await expect(shell.goldBadge('outage')).toHaveCount(0);

    // The stream goes down and stays down, each attempt to open it again failing: the page says so
    // under its tint (F149).
    await outage.drop();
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

  test('shows Pilot updating its store while the store’s update holds, since it was made, before the halts’, and goes at its lift', async ({
    page,
    people,
    shell,
    controller,
    conditions,
    storeUpdate,
    deploymentSse,
  }) => {
    await people.signIn();
    await shell.open('/profile');
    await deploymentSse.ensureConnected();
    await waitForUiState(page, 'shell.conditions', 'ready');
    await expect(shell.goldBadge('store_update')).toHaveCount(0);

    const { made_at } = await storeUpdate.make();
    const held = (await conditions.read()).find((condition) => condition.code === 'store_update');
    expect(Date.parse(held!.since)).toBe(Date.parse(made_at));
    const since = await page.evaluate(
      (at) => new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit' }).format(new Date(at)),
      made_at,
    );

    // The server tells the open browsers at its timer's next tick.
    await expect(shell.goldBadge('store_update')).toHaveText(`Pilot is updating since ${since}`, { timeout: TICKS_MS });
    await expect(shell.goldBadge('store_update')).toHaveAttribute('title', updatingLine(since));
    await expect(shell.goldBadges.getByRole('button')).toHaveCount(0);

    await controller.usage({ seven_day: 0.92, five_hour: 0.1 });
    await expect(shell.goldBadge('week_halt')).toBeVisible();
    const badges = shell.goldBadges.getByTestId('shell.gold-badges.badge');
    expect(await badges.evaluateAll((each) => each.map((badge) => badge.getAttribute('data-condition')))).toEqual([
      'store_update',
      'week_halt',
    ]);

    await page.setViewportSize(PHONE);
    await expect(shell.goldLine('store_update')).toHaveText('Pilot is updating');
    await shell.goldLine('store_update').click();
    await expect(shell.goldText(shell.goldFlyout)).toHaveText(updatingLine(since));

    // Its flyout goes with it.
    await storeUpdate.lift();
    await expect(shell.goldLine('store_update')).toHaveCount(0);
    await expect(shell.goldFlyout).toHaveCount(0);
    await expect(shell.goldLine('week_halt')).toBeVisible();
  });

  test('on a phone keeps each condition to one line, its words cut where the width runs out, and opens its whole line in a flyout on a tap', async ({
    page,
    people,
    shell,
    profile,
    controller,
    deploymentSse,
  }) => {
    await people.signIn();
    await controller.usage({ seven_day: 0.92, five_hour: 0.8 });
    await shell.open('/profile');
    await deploymentSse.ensureConnected();
    await page.setViewportSize(PHONE);

    // A line each across the page's width, the badge's words on it, one line high.
    const week = shell.goldLine('week_halt');
    const fiveHour = shell.goldLine('five_hour_halt');
    await expect(week).toHaveText('Halted at the week’s limit');
    await expect(fiveHour).toHaveText('Halted at the five-hour limit');
    const oneLine = await shell.goldLineWords(week).evaluate((words) => parseFloat(getComputedStyle(words).lineHeight));
    const lineBoxes = async () => {
      const boxes = await Promise.all([week, fiveHour].map((line) => line.boundingBox()));
      return boxes.map((box) => box!);
    };
    for (const box of await lineBoxes()) {
      expect(box).toMatchObject({ x: 0, width: PHONE.width });
      // The words' one line, the line's 8px above and under it and its rule, at the phone's zoom.
      expect(box.height).toBeCloseTo((oneLine + 17) * PHONE_ZOOM, 0);
    }
    const [first, second] = await lineBoxes();
    expect(second.y).toBeCloseTo(first.y + first.height, 0);
    for (const line of [week, fiveHour]) {
      expect(await shell.goldLineWords(line).evaluate((words) => words.scrollWidth <= words.clientWidth)).toBe(true);
    }

    // Narrower than its words: they are cut with an ellipsis, the line as high, its chevron inside it.
    await page.setViewportSize(NARROW);
    await expect.poll(async () => (await fiveHour.boundingBox())?.width).toBe(NARROW.width);
    await expect(shell.goldLineWords(fiveHour)).toHaveCSS('text-overflow', 'ellipsis');
    expect(await shell.goldLineWords(fiveHour).evaluate((words) => words.scrollWidth > words.clientWidth)).toBe(true);
    for (const box of await lineBoxes()) expect(box.height).toBeCloseTo(first.height, 0);
    const chevron = (await fiveHour.locator('.chev').boundingBox())!;
    expect(chevron.x + chevron.width).toBeLessThanOrEqual(NARROW.width - 14);
    await page.setViewportSize(PHONE);
    await expect.poll(async () => (await fiveHour.boundingBox())?.width).toBe(PHONE.width);

    // A tap opens the line's flyout under the bar, within the page: the whole line, and the week's overrule.
    await week.click();
    await expect(week).toHaveAttribute('aria-expanded', 'true');
    await expect(shell.goldText(shell.goldFlyout)).toHaveText(WEEK_LINE);
    await expect(shell.goldOverrule(shell.goldFlyout)).toHaveText('Go on to 97%');
    const flyout = (await shell.goldFlyout.boundingBox())!;
    expect(flyout.x).toBeGreaterThanOrEqual(0);
    expect(flyout.x + flyout.width).toBeLessThanOrEqual(PHONE.width);
    expect(flyout.y).toBeGreaterThanOrEqual(second.y + second.height);
    // The lines stand as they stood.
    expect(await lineBoxes()).toEqual([first, second]);

    // A tap on the other line closes it and does nothing else; the next opens that line's own,
    // which has no button.
    await fiveHour.click();
    await expect(shell.goldFlyout).toHaveCount(0);
    await fiveHour.click();
    await expect(shell.goldText(shell.goldFlyout)).toHaveText(FIVE_HOUR_LINE);
    await expect(shell.goldFlyout.getByRole('button')).toHaveCount(0);
    await expect(week).toHaveAttribute('aria-expanded', 'false');

    // A tap outside it closes it and does nothing else, here on the alarms' switch; its line's own
    // tap closes it too.
    await expect(profile.alarms).toBeChecked();
    await profile.alarms.click();
    await expect(shell.goldFlyout).toHaveCount(0);
    await expect(profile.alarms).toBeChecked();
    await fiveHour.click();
    await expect(shell.goldFlyout).toHaveCount(1);
    await fiveHour.click();
    await expect(shell.goldFlyout).toHaveCount(0);
    await expect(fiveHour).toBeVisible();
  });

  test('gives way first where the top bar is too short for the tabs and every badge: each badge its icon alone, its words in its title and popover; its words again where the bar has room', async ({
    page,
    people,
    shell,
    controller,
  }) => {
    await people.signIn();
    await controller.usage({ seven_day: 0.92, five_hour: 0.8 });
    // At the narrow width the drawer's toggle stands in the bar too.
    await page.setViewportSize({ width: 1199, height: 800 });
    await shell.open('/profile');
    const [week, fiveHour] = [shell.goldBadge('week_halt'), shell.goldBadge('five_hour_halt')];
    await expect(fiveHour).toBeVisible();
    await expect(week).toBeVisible();
    await expect(shell.drawerToggle).toBeVisible();
    const words = shell.goldBadges.getByTestId('shell.gold-badges.badge.words');
    const widths = () => words.evaluateAll((each) => each.map((element) => element.getBoundingClientRect().width));
    for (const width of await widths()) expect(width).toBeGreaterThan(100);
    // The width the bar needs with the words: the window's, less what its spacer takes.
    const need = 1199 - (await shell.topBar.locator('.spacer').evaluate((spacer) => spacer.getBoundingClientRect().width));
    expect(need).toBeGreaterThan(920);
    const tabs = await shell.screens.boundingBox();

    // Too short: each badge its icon alone, its words its title's and its popover's; the tabs as they were.
    await page.setViewportSize({ width: Math.floor(need) - 10, height: 800 });
    await expect.poll(widths).toEqual([1, 1]);
    for (const badge of [week, fiveHour]) expect((await badge.boundingBox())!.width).toBeLessThan(60);
    await expect(fiveHour).toHaveAttribute('title', FIVE_HOUR_LINE);
    await expect(fiveHour).toHaveText(/^Halted at the five-hour limit since \d\d:\d\d$/);
    expect(await shell.screens.boundingBox()).toEqual(tabs);
    const right = await shell.topBar.evaluate((bar) => bar.lastElementChild!.getBoundingClientRect().right);
    expect(right).toBeLessThanOrEqual(Math.floor(need) - 10 - 20);
    await week.click();
    await expect(shell.goldText(shell.goldPopover)).toHaveText(WEEK_LINE);
    await page.keyboard.press('Escape');

    // Room again: the words.
    await page.setViewportSize({ width: Math.ceil(need) + 10, height: 800 });
    await expect.poll(async () => (await widths()).every((width) => width > 100)).toBe(true);
  });

  test('stays away while the controller answers about one environment alone', async ({
    page,
    people,
    projects,
    shell,
    controller,
    conditions,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Worker'), members: [me.handle!] });
    await shell.open('/profile');
    await deploymentSse.ensureConnected();
    await waitForUiState(page, 'shell.conditions', 'ready');

    // The environment the start creates is held `provisioning` until its worker is unreachable.
    await controller.settleCreates(null);
    const work = await projects.startWork(project, {
      title: 'Renaming the badge',
      brief: 'Rename the badge.',
      cwd: '/work/Example',
    });
    const { id: environment } = await projects.environment(project, work);
    // Its worker's 502 worker-unreachable fails the start, and holds no work.
    await controller.unreachable(environment);
    await controller.setStatus(environment, 'running');
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('failed');
    expect(await conditions.read()).toEqual([]);
    await expect(shell.goldBadge('outage')).toHaveCount(0);
    await expect(shell.goldLine('outage')).toHaveCount(0);
  });
});
