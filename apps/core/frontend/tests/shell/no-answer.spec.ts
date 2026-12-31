/**
 * An app that doesn't answer while Core does, with the real shell and the tests' tiny app going wrong: the bar and the
 * navigation stay, the app's place says so, and the app opens by itself once it answers. The page's clock goes as the
 * test says.
 */

import type { Page } from '@playwright/test';
import { expect, test } from '../support/fixtures';
import { expectConsoleError } from '../support/helpers';

const PHONE = { width: 390, height: 844 };

/** Signed in on the page at `path`, its clock stopped from there on. */
async function opened(page: Page, shell: { open: (path: string) => Promise<void> }, path: string): Promise<void> {
  await page.clock.install();
  await shell.open(path);
  await page.clock.pauseAt((await page.evaluate(() => new Date().getTime())) + 100);
}

test('says so in its place under the bar, and opens by itself at the address of the moment that it answers', { tag: ['@core', '@flow'] }, async ({ page, people, shell, apps }) => {
  await expectConsoleError(page, /502/);
  await apps.answers('harbour', 'not');
  await people.signIn();
  await opened(page, shell, '/harbour/ships/7');
  // Nobody sees the page that came.
  await expect(apps.harbour.inside.getByText('502 Bad Gateway')).toBeAttached();
  await expect(apps.harbour.element).toHaveCSS('visibility', 'hidden');
  await expect(apps.noAnswer).toHaveCount(0);

  await page.clock.runFor(5000);
  await expect(apps.noAnswer).toContainText('Harbour doesn’t answer');
  await expect(shell.topBar).toBeVisible();
  await expect(apps.harbour.element).toHaveCSS('visibility', 'hidden');

  // Each time a little later, for as long as it takes.
  for (const wait of [1000, 2000, 4000, 5000, 5000]) {
    const asked = page.waitForResponse((response) => response.url().endsWith('/ui/harbour/ships/7'));
    await page.clock.runFor(wait);
    expect((await asked).status()).toBe(502);
    await expect(apps.harbour.inside.getByText('502 Bad Gateway')).toBeAttached();
    await expect(apps.noAnswer).toBeVisible();
  }

  await apps.entry('Charts').click();
  await expect(page).toHaveURL('/harbour/charts');
  await apps.answers('harbour', 'well');
  await page.clock.runFor(5000);
  await expect(apps.harbour.address).toHaveText('/harbour/charts');
  await expect(apps.harbour.name).toBeVisible();
  await expect(apps.harbour.element).toHaveAttribute('src', '/ui/harbour/charts');
  await expect(apps.noAnswer).toHaveCount(0);
});

test('one that answers late says so meanwhile, and is not asked anew while its page loads', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await apps.answers('harbour', 'late');
  await people.signIn();
  let asked = 0;
  page.on('request', (request) => {
    if (new URL(request.url()).pathname === '/ui/harbour/') asked += 1;
  });
  await opened(page, shell, '/harbour');
  await page.clock.runFor(5000);
  await expect(apps.noAnswer).toBeVisible();
  await page.clock.runFor(20_000);
  expect(asked).toBe(1);

  await apps.answers('harbour', 'well');
  await expect(apps.harbour.name).toBeVisible();
  await expect(apps.noAnswer).toHaveCount(0);
  expect(asked).toBe(1);

  // Its page came at last, and stays.
  await page.clock.runFor(60_000);
  await expect(apps.harbour.name).toBeVisible();
  expect(asked).toBe(1);
});

test('one whose page never comes is asked anew after half a minute', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await apps.answers('harbour', 'late');
  await people.signIn();
  await opened(page, shell, '/harbour');
  await page.clock.runFor(5000);
  await expect(apps.noAnswer).toBeVisible();
  const again = page.waitForRequest((request) => new URL(request.url()).pathname === '/ui/harbour/');
  await page.clock.runFor(30_000);
  await again;
  await apps.answers('harbour', 'well');
  await expect(apps.harbour.name).toBeVisible();
});

test('on a phone the navigation comes once the app has connected, or is late, so that there is a way out of it', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await page.setViewportSize(PHONE);
  await apps.answers('harbour', 'late');
  await people.signIn();
  await opened(page, shell, '/harbour');
  await expect(apps.harbour.element).toBeAttached();
  await expect(apps.tabs).toHaveCount(0);
  await page.clock.runFor(5000);
  await expect(apps.noAnswer).toBeVisible();

  await apps.tab('Lighthouse').click();
  await expect(apps.lighthouse.name).toBeVisible();
  await expect(apps.noAnswer).toHaveCount(0);
  await expect(apps.tabs).toBeVisible();

  // Out of view it is asked on, and hears as it answers that it is hidden.
  await apps.answers('harbour', 'well');
  await expect(apps.harbour.shown).toHaveText('hidden');
  await expect(apps.harbour.screen).toHaveText(`on a phone, ${PHONE.width} wide at first`);
  await apps.tab('Harbour').click();
  await expect(apps.harbour.name).toBeVisible();
});
