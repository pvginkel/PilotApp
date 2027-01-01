/**
 * What an app puts into the shell's own page, with the real shell and the tests' tiny app in its frames: the page's
 * title, a phone's navigation and the bar of its home, and the dimming under a modal dialog. Each is there while the
 * app's frame shows, goes with it, and is back with it. What the parts of an app say together is pilot-core-frame's
 * wants.test.ts's, and how dark the page is and what a press on it does src/components/shell/dimmed.browser.test.tsx's.
 */

import type { Page } from '@playwright/test';
import { expect, test } from '../support/fixtures';

const PHONE = { width: 390, height: 844 };

const OWN_TITLE = 'Pilot - AI powered work orchestration';

/** What has the focus, in the page's own document and in the harbour's. */
const focused = (page: Page) =>
  page.evaluate(() => {
    const inside = document.querySelector<HTMLIFrameElement>('[data-testid="shell.frame.harbour"]')!;
    return [document.activeElement === inside ? 'the frame' : document.activeElement?.tagName, inside.contentDocument!.activeElement?.textContent];
  });

/** The test id of what a press on the middle of each part of the page's own would land on. */
const under = (page: Page, ...testIds: string[]) =>
  page.evaluate(
    (testIds) =>
      testIds.map((testId) => {
        const { x, y, width, height } = document.querySelector(`[data-testid="${testId}"]`)!.getBoundingClientRect();
        return document.elementFromPoint(x + width / 2, y + height / 2)?.getAttribute('data-testid');
      }),
    testIds,
  );

/** On a phone the lighthouse puts its home under its lamp, which Elsewhere leads to: two entries back from there. */
async function backOverTheLamp(page: Page): Promise<void> {
  await expect(page).toHaveURL(/lamp/);
  await page.goBack();
  await expect(page).toHaveURL('/lighthouse');
  await page.goBack();
}

test('the title is the one of the app that shows, and the page’s own where that has none', { tag: ['@core', '@flow'] }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour/ships/7');
  await expect(page).toHaveTitle('Ship 7');
  await apps.entry('Lighthouse').click();
  await expect(apps.lighthouse.name).toBeVisible();
  await expect(page).toHaveTitle(OWN_TITLE);
  await apps.lighthouse.link('Ship 8').click();
  await expect(page).toHaveTitle('Ship 8');

  // What a hidden app says is there as it shows again.
  await apps.harbour.press('Ship 8');
  await apps.harbour.press('Keep the tab');
  await page.goBack();
  await expect(page).toHaveTitle(OWN_TITLE);
  await page.goBack();
  await apps.areAt('harbour', '/harbour/ships/7');
  await expect(page).toHaveTitle('Ship 7');
  await apps.harbour.link('Elsewhere').click();
  await expect(apps.lighthouse.name).toBeVisible();
  await expect(page).toHaveTitle(OWN_TITLE);
});

test('on a phone the bar of the home and the navigation are there as the app that shows has them', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await page.setViewportSize(PHONE);
  await people.signIn({ name: 'Ada Example' });
  await shell.open('/harbour');
  await expect(shell.homeHead).toContainText('Pilot');
  await expect(shell.avatar).toHaveText('AE');
  await expect(shell.homeHead.getByTestId('shell.usage')).toBeVisible();
  await expect(apps.tabs).toBeVisible();
  const [head, frame, tabs] = await Promise.all([shell.homeHead, apps.harbour.element, apps.tabs].map(async (part) => (await part.boundingBox())!));
  expect([head.y, head.width, tabs.y + tabs.height]).toEqual([0, PHONE.width, PHONE.height]);
  expect(frame.y).toBeCloseTo(head.height, 0);
  expect(frame.y + frame.height).toBeCloseTo(tabs.y, 0);

  // The menu opens over the frame.
  await shell.user.click();
  await expect(shell.theme).toBeVisible();
  expect(await under(page, 'shell.profile.theme')).toEqual(['shell.profile.theme']);
  await page.keyboard.press('Escape');
  await expect(shell.theme).toHaveCount(0);

  await apps.tab('Ships').click();
  await expect(shell.homeHead).toHaveCount(0);
  await expect(shell.usage).toHaveCount(0);
  await expect(apps.tabs).toBeVisible();
  await page.goBack();
  await expect(shell.homeHead).toBeVisible();

  await apps.harbour.button('Open the log').click();
  await expect(apps.tabs).toHaveCount(0);
  await expect(shell.homeHead).toHaveCount(0);
  expect(await apps.harbour.element.boundingBox()).toEqual({ x: 0, y: 0, ...PHONE });
  await apps.harbour.link('Elsewhere').click();
  await expect(apps.lighthouse.name).toBeVisible();
  await expect(apps.tabs).toBeVisible();
  await backOverTheLamp(page);
  await apps.areAt('harbour', '/harbour/log');
  await expect(apps.tabs).toHaveCount(0);

  // Off a phone the bar and its entries stand, whatever the app wants on one.
  await page.setViewportSize({ width: 1280, height: 720 });
  await expect(apps.entries).toBeVisible();
  await page.goBack();
  await expect(apps.harbour.address).toHaveText('/harbour');
  await expect(shell.homeHead).toHaveCount(0);
  await expect(shell.topBar).toBeVisible();
});

test('on a phone neither shows for a moment before the app has said that it wants none', { tag: '@platform' }, async ({ page, people, shell, apps }) => {
  await page.setViewportSize(PHONE);
  await page.addInitScript(() => {
    if (window.parent !== window) return;
    new MutationObserver(() => {
      if (document.querySelector('[data-testid="shell.tabs"], [data-testid="shell.home-head"]')) document.documentElement.dataset.flashed = 'yes';
    }).observe(document, { childList: true, subtree: true });
  });
  await people.signIn();
  await shell.open('/harbour/log');
  await expect(apps.harbour.name).toBeVisible();
  await expect(apps.harbour.shown).toHaveText('shown');
  await expect(page.locator(':root')).not.toHaveAttribute('data-flashed');
  // It would have been seen.
  await apps.harbour.press('Elsewhere');
  await expect(apps.tabs).toBeVisible();
  await expect(page.locator(':root')).toHaveAttribute('data-flashed', 'yes');
});

test.describe('Under a modal dialog of the app’s that shows', () => {
  test('the bar is dimmed, a press on it closes the dialog and does nothing else, and nothing of the bar’s takes a key or the focus', { tag: ['@core', '@flow'] }, async ({ page, people, shell, apps }) => {
    await people.signIn();
    await shell.open('/harbour');
    await expect(apps.harbour.name).toBeVisible();
    await expect(shell.dimmed).toHaveCount(0);
    // The page's own bar has the focus as the dialog opens.
    await shell.user.focus();
    await apps.harbour.press('Cast off');
    await expect(apps.harbour.dialog).toBeVisible();
    await expect(shell.dimmed).toBeVisible();
    expect(await focused(page)).toEqual(['the frame', 'Stay']);
    expect(await under(page, 'app-shell.topbar.user', 'shell.entries')).toEqual(['shell.dimmed', 'shell.dimmed']);
    for (let step = 0; step < 4; step += 1) {
      await page.keyboard.press('Tab');
      expect((await focused(page))[0]).toBe('the frame');
    }
    await shell.user.evaluate((avatar: HTMLElement) => avatar.focus());
    expect((await focused(page))[0]).toBe('the frame');

    const { x, y, width, height } = (await shell.user.boundingBox())!;
    await page.mouse.click(x + width / 2, y + height / 2);
    await expect(apps.harbour.dialog).toHaveCount(0);
    await expect(shell.dimmed).toHaveCount(0);
    await expect(shell.theme).toHaveCount(0);
    await expect(page).toHaveURL('/harbour');
    expect((await focused(page))[0]).toBe('the frame');

    await shell.user.click();
    await expect(shell.theme).toBeVisible();
  });

  test('it is dimmed for as long as the frame shows and its page is there, a phone’s head and navigation too', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
    await page.setViewportSize(PHONE);
    await people.signIn();
    await shell.open('/harbour');
    await apps.harbour.button('Cast off').click();
    await expect(apps.harbour.dialog).toBeVisible();
    await expect(shell.dimmed).toBeVisible();
    expect(await under(page, 'app-shell.topbar.user', 'shell.tabs', 'shell.frame.harbour')).toEqual(['shell.dimmed', 'shell.dimmed', 'shell.frame.harbour']);

    await apps.harbour.press('Elsewhere');
    await expect(apps.lighthouse.name).toBeVisible();
    await expect(shell.dimmed).toHaveCount(0);
    await expect(apps.tabs).toBeVisible();
    await backOverTheLamp(page);
    await expect(apps.harbour.dialog).toBeVisible();
    await expect(shell.dimmed).toBeVisible();

    await apps.harbour.inside.locator(':root').evaluate(() => location.reload());
    await expect(shell.dimmed).toHaveCount(0);
    await expect(apps.harbour.name).toBeVisible();
    await expect(apps.harbour.dialog).toHaveCount(0);
    await apps.harbour.button('Cast off').click();
    await expect(shell.dimmed).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(shell.dimmed).toHaveCount(0);
  });

  test('a toast stands over it, and a press on that leaves the dialog and the focus as they are', { tag: '@flow' }, async ({ page, people, shell, apps, toastHelper }) => {
    await people.signIn();
    await shell.open('/harbour');
    await apps.harbour.button('Copy').click();
    await apps.harbour.button('Cast off').click();
    await expect(shell.dimmed).toBeVisible();
    await expect.poll(async () => (await focused(page))[0]).toBe('the frame');
    await toastHelper.dismissToast();
    await toastHelper.expectNoToast();
    await expect(apps.harbour.dialog).toBeVisible();
    expect(await focused(page)).toEqual(['the frame', 'Stay']);
  });
});
