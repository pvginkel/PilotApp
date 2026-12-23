/**
 * The usage ring's popover (F196.3, F196.4), on the app's plain popover surface: it opens on a
 * press on the ring, and its button again, a press outside, which does nothing else, or Esc closes
 * it, Esc in its place in the keys' order. It holds the plan's limits off the usage endpoint's
 * answer, a line each with its name, when it resets and its share over its bar, which takes the
 * ring's amber and red, then the week by product; one the app has no words for under the endpoint's
 * own name; without an answer the week's limit alone, and before any figures none; a stale
 * reading's under their age. An open one follows the figures. On a phone it spans the page under
 * the head. The answers are invented (`usage-answer.ts`).
 */

import type { Page } from '@playwright/test';
import { cssColour } from '../support/contrast';
import { expect, test } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { PHONE_ZOOM } from '../support/screen';
import { fromNow, usageAnswer } from '../support/usage-answer';

const PHONE = { width: 390, height: 844 };
const HOUR = 60 * 60_000;
const DAY = 24 * HOUR;
/** The colours of a limit's bar: under 75%, from there and from 90%. */
const PRIMARY = 'hsl(var(--primary))';
const AMBER = 'hsl(32 90% 52%)';
const RED = 'hsl(4 72% 58%)';

/** An instant `ms` from now, on a whole minute. */
const ahead = (ms: number) => new Date(Math.ceil(fromNow(ms).getTime() / 60_000) * 60_000);

/** `at` in the page's zone, as `options` has it. */
const inPage = (page: Page, at: Date, options: Intl.DateTimeFormatOptions) =>
  page.evaluate(([instant, format]) => new Intl.DateTimeFormat('en-GB', format).format(new Date(instant)), [at.toISOString(), options] as const);
const clock = (page: Page, at: Date) => inPage(page, at, { hour: '2-digit', minute: '2-digit' });
/** "Thu 10:00". */
const weekclock = async (page: Page, at: Date) => `${await inPage(page, at, { weekday: 'short' })} ${await clock(page, at)}`;
/** "19 Nov, 10:00". */
const dated = async (page: Page, at: Date) => `${await inPage(page, at, { day: 'numeric', month: 'short' })}, ${await clock(page, at)}`;

test.describe('The usage ring’s popover', () => {
  test('holds the plan’s limits, each with its reset and its share over its bar in the ring’s amber and red, then the week by product in the primary, and follows the figures as they move', { tag: '@core' }, async ({
    page,
    people,
    controller,
    shell,
    usage,
    deploymentSse,
  }) => {
    await people.signIn();
    const resets = ahead(3 * DAY);
    // A fraction of a second off the minute, either way, as the endpoint gives them.
    const early = new Date(resets.getTime() - 9).toISOString();
    const late = new Date(resets.getTime() + 9).toISOString();
    const soon = ahead(2 * HOUR);
    const far = ahead(9 * DAY);
    const limits = [
      { kind: 'session', percent: 12, resets_at: soon.toISOString(), scope: null },
      { kind: 'weekly_all', percent: 62, resets_at: early, scope: null },
      { kind: 'weekly_scoped', percent: 75, resets_at: late, scope: { model: { display_name: 'Heron' } } },
      { kind: 'weekly_scoped', percent: 91, resets_at: far.toISOString(), scope: { model: { display_name: 'Egret' } } },
    ];
    const products = [
      { display_name: 'Workbench', percent: 91 },
      { display_name: 'Sketchpad', percent: 9 },
    ];
    await controller.usage({ seven_day: 0.62, five_hour: 0.12 }, { answer: usageAnswer({}, { limits, products }) });
    await shell.open('/profile');
    await deploymentSse.ensureConnected();
    await expect(usage.ring).toHaveAccessibleName('The week’s usage: 62% of the quota');
    await usage.ring.click();

    await expect(usage.popover).toHaveRole('dialog');
    await expect(usage.limitsHeading).toHaveText('The plan’s limits');
    const lines = [
      ['Five hours', await weekclock(page, soon), 12, PRIMARY],
      ['Week, all models', await weekclock(page, resets), 62, PRIMARY],
      ['Week, Heron', await weekclock(page, resets), 75, AMBER],
      ['Week, Egret', await dated(page, far), 91, RED],
    ] as const;
    await expect(usage.limits).toHaveCount(lines.length);
    for (const [index, [name, at, percent, colour]] of lines.entries()) {
      const limit = usage.limit(index);
      await expect(limit.name).toHaveText(name);
      await expect(limit.resets).toHaveText(`resets ${at}`);
      await expect(limit.share).toHaveText(`${percent}%`);
      await expect(limit.bar.locator('span')).toHaveCSS('background-color', await cssColour(page, colour));
      expect(await usage.barFill(limit.bar)).toBe(percent);
    }

    await expect(usage.productsSection.getByRole('heading')).toHaveText('The week by product');
    await expect(usage.products).toHaveCount(products.length);
    for (const [index, { display_name, percent }] of products.entries()) {
      const product = usage.product(index);
      await expect(product.name).toHaveText(display_name);
      await expect(product.share).toHaveText(`${percent}%`);
      // A product's share of the week is no limit: its bar stays the primary.
      await expect(product.bar.locator('span')).toHaveCSS('background-color', await cssColour(page, PRIMARY));
      expect(await usage.barFill(product.bar)).toBe(percent);
    }

    // The next poll's figures, in the popover as it stands open.
    await controller.usage(
      { seven_day: 0.76, five_hour: 0.12 },
      { answer: usageAnswer({}, { limits: [{ kind: 'weekly_all', percent: 76, resets_at: early, scope: null }], products: [{ display_name: 'Workbench', percent: 100 }] }) },
    );
    await expect(usage.limits).toHaveCount(1);
    await expect(usage.limit(0).share).toHaveText('76%');
    await expect(usage.limit(0).bar.locator('span')).toHaveCSS('background-color', await cssColour(page, AMBER));
    await expect(usage.products).toHaveCount(1);
    await expect(usage.product(0).share).toHaveText('100%');
  });

  test('stands under the ring on the page’s surface, and closes on the ring again, on a press outside it, which does nothing else, and on Esc', async ({ page, people, shell, usage }) => {
    await people.signIn();
    await shell.open('/profile');

    await expect(usage.ring).toHaveAttribute('aria-expanded', 'false');
    await usage.ring.click();
    await expect(usage.ring).toHaveAttribute('aria-expanded', 'true');
    await expect(usage.popover).toBeVisible();
    await expect(usage.popover).toHaveCSS('background-color', await cssColour(page, 'hsl(var(--background))'));
    const [ring, popover] = await Promise.all([usage.ring.boundingBox(), usage.popover.boundingBox()]);
    expect(popover!.y).toBeCloseTo(ring!.y + ring!.height + 10, 0);
    expect(popover!.x + popover!.width).toBeCloseTo(ring!.x + ring!.width, 0);
    // A press in it is no press outside.
    await usage.limitsHeading.click();
    await expect(usage.popover).toBeVisible();

    await usage.ring.click();
    await expect(usage.popover).toHaveCount(0);
    await expect(usage.ring).toHaveAttribute('aria-expanded', 'false');

    // The dashboard's tab takes no press while it closes the popover; the next one goes there.
    await usage.ring.click();
    await shell.dashboardTab.click();
    await expect(usage.popover).toHaveCount(0);
    await expect(shell.projectsTab).toHaveAttribute('aria-current', 'page');
    await expect(page).toHaveURL(/\/profile$/);
    await shell.dashboardTab.click();
    await expect(shell.dashboardTab).toHaveAttribute('aria-current', 'page');

    await usage.ring.click();
    await expect(usage.popover).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(usage.popover).toHaveCount(0);
  });

  test('is Esc’s after a session log’s popover, whichever opened last', async ({ page, people, projects, sessionLog, usage }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Esc'), members: [me.handle!] });
    const work = await projects.startWork(project, { title: 'Counting the herons', brief: 'Count the herons.', cwd: '/work/Example' });
    await sessionLog.open(project, work);
    await expect(sessionLog.overlay).toBeVisible();
    // By the keyboard: a press on the ring would close the session log, being outside it.
    await usage.ring.press('Enter');
    await expect(usage.popover).toBeVisible();

    await page.keyboard.press('Escape');
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(usage.popover).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(usage.popover).toHaveCount(0);
  });

  test('has a limit the app has no words for as a line like the others, under the endpoint’s own name for it, or with none as another limit', async ({ people, controller, shell, usage }) => {
    await people.signIn();
    const limits = [
      { kind: 'weekly_all', percent: 40, resets_at: ahead(DAY).toISOString(), scope: null },
      { kind: 'monthly_all', percent: 33, resets_at: ahead(20 * DAY).toISOString(), scope: null },
      { kind: 'monthly_scoped', percent: 80, resets_at: null, scope: { model: { display_name: 'Heron' } } },
      { percent: 5, resets_at: null, scope: null },
      { percent: 6, resets_at: null, scope: { model: { display_name: 'Egret' } } },
      // Without a share there is nothing to draw.
      { kind: 'daily_all', resets_at: null, scope: null },
    ];
    await controller.usage({ seven_day: 0.4 }, { answer: usageAnswer({}, { limits }) });
    await shell.open('/profile');
    await usage.ring.click();

    await expect(usage.limits.getByTestId('shell.usage.limit.name')).toHaveText([
      'Week, all models',
      'monthly_all',
      'monthly_scoped, Heron',
      'Another limit',
      'Another limit, Egret',
    ]);
    await expect(usage.limits.getByTestId('shell.usage.limit.share')).toHaveText(['40%', '33%', '80%', '5%', '6%']);
    // One the endpoint gives no reset for says none.
    await expect(usage.limits.getByTestId('shell.usage.limit.resets')).toHaveCount(2);
    expect(await usage.barFill(usage.limit(3).bar)).toBe(5);
  });

  test('holds the week’s limit alone, from the reading’s own share, where it came without an answer, and before any figures says that there are none yet', async ({
    page,
    people,
    controller,
    shell,
    usage,
    deploymentSse,
  }) => {
    await people.signIn();
    await controller.usage({ seven_day: 0.43, five_hour: 0.2 }, { answer: null });
    await shell.open('/profile');
    await deploymentSse.ensureConnected();
    await usage.ring.click();
    await expect(usage.limits).toHaveCount(1);
    await expect(usage.limit(0).name).toHaveText('Week, all models');
    await expect(usage.limit(0).resets).toHaveText(/^resets /);
    await expect(usage.limit(0).share).toHaveText('43%');
    await expect(usage.productsSection).toHaveCount(0);
    await expect(usage.none).toHaveCount(0);

    // A reading that leaves the week out, as before the first: the ring empty, the popover says so.
    await controller.usage({ five_hour: 0.2 }, { answer: null });
    await expect(usage.none).toHaveText('No figures to show yet');
    await expect(usage.limits).toHaveCount(0);
    await expect(usage.limitsHeading).toHaveText('The plan’s limits');
    await expect(usage.ring).toHaveAccessibleName('The week’s usage: no figure to show');
    await page.keyboard.press('Escape');
    await expect(usage.popover).toHaveCount(0);
  });

  test('says how old a stale reading’s figures are, and keeps them under their age once the week counts as reset and the ring is empty', async ({
    page,
    people,
    controller,
    conditions,
    shell,
    usage,
    deploymentSse,
  }) => {
    await people.signIn();
    await controller.usage({ seven_day: 0.58, five_hour: 0.1 }, { weekResetsAt: fromNow(-8 * DAY) });
    await shell.open('/profile');
    await deploymentSse.ensureConnected();
    await usage.ring.click();
    await expect(usage.limitsHeading).toHaveText('The plan’s limits');

    await controller.usageStale();
    const takenAt = new Date((await conditions.usage()).as_of!);
    await expect(usage.limitsHeading).toHaveText(`The plan’s limits, as of ${await clock(page, takenAt)}`);
    await expect(usage.ring).toHaveAccessibleName('The week’s usage: no figure to show');
    await expect(usage.limits.getByTestId('shell.usage.limit.name')).toHaveText(['Five hours', 'Week, all models']);
    await expect(usage.limit(1).share).toHaveText('58%');
    await expect(usage.products).toHaveCount(2);

    // The next poll that works: the age goes, and the ring has its share again.
    await controller.usage({ seven_day: 0.03, five_hour: 0.1 });
    await expect(usage.limitsHeading).toHaveText('The plan’s limits');
    await expect(usage.ring).toHaveAccessibleName('The week’s usage: 3% of the quota');
  });

  test('spans the page under the home’s head on a phone, 8px in from each side, 420px at most, a long name wrapping beside its share', async ({ page, people, controller, shell, usage }) => {
    await page.setViewportSize(PHONE);
    await people.signIn();
    const limits = [
      { kind: 'weekly_all', percent: 40, resets_at: ahead(DAY).toISOString(), scope: null },
      { kind: 'a_limit_whose_name_is_longer_than_its_line_has_room_for', percent: 50, resets_at: ahead(DAY).toISOString(), scope: null },
    ];
    const products = [{ display_name: 'A workbench whose name is longer than its row has room for', percent: 100 }];
    await controller.usage({ seven_day: 0.4 }, { answer: usageAnswer({}, { limits, products }) });
    await shell.open();
    await usage.ring.click();

    await expect(usage.limits).toHaveCount(2);
    const popover = (await usage.popover.boundingBox())!;
    const head = (await shell.homeHead.boundingBox())!;
    expect(popover.x).toBeCloseTo(8 * PHONE_ZOOM, 0);
    expect(popover.width).toBeCloseTo(PHONE.width - 16 * PHONE_ZOOM, 0);
    expect(popover.y).toBeCloseTo(head.y + head.height + 6 * PHONE_ZOOM, 0);
    const oneLine = (await usage.limit(0).name.boundingBox())!.height;
    for (const row of [usage.limit(1), usage.product(0)]) {
      expect((await row.name.boundingBox())!.height).toBeGreaterThan(oneLine * 1.5);
      const share = (await row.share.boundingBox())!;
      expect(share.x + share.width).toBeLessThanOrEqual(popover.x + popover.width - 14 * PHONE_ZOOM);
      expect((await row.bar.boundingBox())!.width).toBeGreaterThan(40);
    }

    // A tap outside it closes it and does nothing else; the ring's own tap too.
    await shell.homeChatTab.click();
    await expect(usage.popover).toHaveCount(0);
    await expect(shell.homeProjectsTab).toHaveAttribute('aria-selected', 'true');
    await usage.ring.click();
    await expect(usage.popover).toBeVisible();
    await usage.ring.click();
    await expect(usage.popover).toHaveCount(0);

    // A phone on its side: no wider than 420px, at the head's right.
    await page.setViewportSize({ width: PHONE.height, height: PHONE.width });
    await usage.ring.click();
    const wide = (await usage.popover.boundingBox())!;
    expect(wide.width).toBeCloseTo(420 * PHONE_ZOOM, 0);
    expect(wide.x + wide.width).toBeGreaterThan(PHONE.height - 16 * PHONE_ZOOM);
  });
});
