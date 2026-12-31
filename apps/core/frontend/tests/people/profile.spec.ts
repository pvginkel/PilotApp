/**
 * The profile page (F134) of the real shell, over the tests' tiny app: the way there from the avatar's menu and Back to
 * the app as it was, on a phone over the home; the alarms switch, which Core has (F142.1); and what Enter does in a
 * chat, which the browser has. What the page shows is src/components/people/profile-page.browser.test.tsx's, and what is
 * kept of Enter src/exceptions/enter.browser.test.tsx's.
 */

import type { Page } from '@playwright/test';
import { expect, test } from '../support/fixtures';

const PHONE = { width: 390, height: 844 };

/** Notes from here on whether the page's own screen says "Not Found" for a moment. */
async function watchForNotFound(page: Page): Promise<() => Promise<boolean>> {
  await page.evaluate(() => {
    new MutationObserver(() => {
      if (document.querySelector('.own-screen')?.textContent.includes('Not Found')) document.documentElement.dataset.notFound = 'seen';
    }).observe(document, { childList: true, subtree: true, characterData: true });
  });
  return () => page.evaluate(() => document.documentElement.dataset.notFound === 'seen');
}

test('it opens from the avatar’s menu, alone under the bar, and Back leads to the app as it was left', { tag: ['@core', '@flow'] }, async ({ page, people, shell, apps, profile }) => {
  const me = await people.signIn({ name: 'Ada Example' });
  await shell.open('/harbour/ships/7');
  await apps.areAt('harbour', '/harbour/ships/7');
  await apps.harbour.words.fill('Rain');
  const notFound = await watchForNotFound(page);

  await shell.user.click();
  await shell.profile.click();
  await expect(page).toHaveURL('/profile');
  await expect(profile.name).toHaveText('Ada Example');
  await expect(profile.handle).toHaveText(me.handle!);
  await expect(shell.theme).toHaveCount(0);
  await expect(apps.harbour.element).toHaveCSS('display', 'none');
  await expect(apps.harbour.shown).toHaveText('hidden');
  await expect(apps.entries.locator('[aria-current]')).toHaveCount(0);
  await expect(profile.back).toHaveCount(0);
  expect(await notFound()).toBe(false);

  // Pressed there again, it adds nothing to the history.
  await shell.user.click();
  await shell.profile.click();
  await expect(shell.theme).toHaveCount(0);
  await page.goBack();
  await apps.areAt('harbour', '/harbour/ships/7');
  await expect(profile.root).toHaveCount(0);
  await expect(apps.harbour.words).toHaveValue('Rain');

  await page.goForward();
  await expect(profile.root).toBeVisible();
  await apps.entry('Harbour').click();
  await expect(apps.harbour.name).toBeVisible();
  await expect(apps.harbour.words).toHaveValue('Rain');
});

test('on a phone it lies over the home, opened from there and cold, and its arrow leads back to it', { tag: '@flow' }, async ({ page, people, shell, apps, profile }) => {
  await page.setViewportSize(PHONE);
  await people.signIn();
  await shell.open('/profile');
  await expect(profile.root).toBeVisible();
  // It is the whole of the page, with neither the home's head nor its navigation.
  await expect(shell.homeHead).toHaveCount(0);
  await expect(apps.tabs).toHaveCount(0);
  const { y, height } = (await profile.root.boundingBox())!;
  expect(y + height).toBeCloseTo(PHONE.height, 0);
  await expect(apps.harbour.element).toHaveCount(0);

  await profile.back.click();
  await apps.areAt('harbour', '/harbour');
  await expect(shell.homeHead).toBeVisible();
  await expect(apps.tabs).toBeVisible();

  const entries = await page.evaluate(() => history.length);
  await shell.user.click();
  await shell.profile.click();
  await expect(page).toHaveURL('/profile');
  await expect(profile.root).toBeVisible();
  await expect(apps.tabs).toHaveCount(0);
  await profile.back.click();
  await apps.areAt('harbour', '/harbour');
  // The entry that was there, so the way forward is there too, and a reload keeps what lies under it.
  expect(await page.evaluate(() => history.length)).toBe(entries);
  await page.goForward();
  await expect(profile.root).toBeVisible();
  await page.reload();
  await expect(profile.root).toBeVisible();
  expect(await page.evaluate(() => history.length)).toBe(entries);
  await page.goBack();
  await apps.areAt('harbour', '/harbour');
});

test('the alarms switch turns off and on again, and stays as turned', { tag: '@persist' }, async ({ page, people, shell, profile }) => {
  await people.signIn();
  await shell.open('/profile');
  await expect(profile.alarms).toHaveAttribute('aria-checked', 'true');

  await profile.turnAlarms();
  await expect(profile.alarms).toHaveAttribute('aria-checked', 'false');
  expect((await people.self()).alarms).toBe(false);
  await page.reload();
  await expect(profile.alarms).toHaveAttribute('aria-checked', 'false');

  await profile.turnAlarms();
  await expect(profile.alarms).toHaveAttribute('aria-checked', 'true');
  expect((await people.self()).alarms).toBe(true);
});

test('the alarms switch does nothing while a press waits in an app', { tag: '@flow' }, async ({ page, people, shell, apps, profile }) => {
  const turns: unknown[] = [];
  page.on('request', (request) => {
    if (request.method() === 'PUT') turns.push(request.postDataJSON());
  });
  await people.signIn();
  await shell.open('/harbour');
  await apps.harbour.button('Lift a crate').click();
  await expect(apps.harbour.crates).toHaveText('Crates: 1');
  await shell.user.click();
  await shell.profile.click();
  await profile.alarms.click();
  await apps.harbour.press('Set it down');
  // The word that the harbour's is over comes to the shell a moment later.
  await expect(async () => {
    await profile.alarms.click();
    await expect(profile.alarms).toHaveAttribute('aria-checked', 'false', { timeout: 1000 });
  }).toPass();
  expect(turns).toEqual([{ alarms: false }]);
});

test('what Enter does in a chat is this browser’s, also after a reload, and the list of keys says it', { tag: '@persist' }, async ({ page, people, shell, profile }) => {
  await people.signIn();
  await shell.open('/profile');
  await profile.enterInChat.click();
  await expect(profile.enterInChat).toHaveAttribute('aria-checked', 'true');
  await page.reload();
  await expect(profile.enterInChat).toHaveAttribute('aria-checked', 'true');
  await expect(profile.enterInProjects).toHaveAttribute('aria-checked', 'false');
  await page.keyboard.press('?');
  await expect(shell.keys).toContainText('send, in Chat, where Ctrl+Enter breaks the line');
});
