/**
 * An app that doesn't answer while Core does, with the real shell and the tests' tiny app going wrong: the bar and the
 * navigation stay, the app's place says so, and the app opens by itself once it answers. The page's clock goes as the
 * test says.
 */

import type { Page } from '@playwright/test';
import { stopClock } from '../support/clock';
import { expect, test } from '../support/fixtures';
import { expectConsoleError } from '../support/helpers';

const PHONE = { width: 390, height: 844 };

/** Signed in on the page at `path`, its clock stopped from there on. */
async function opened(page: Page, shell: { open: (path: string) => Promise<void> }, path: string): Promise<void> {
  await page.clock.install();
  await shell.open(path);
  await stopClock(page);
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

test('one that was open and is loaded again in its frame meanwhile says so too, with its page out of sight from then on, and opens by itself', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await expectConsoleError(page, /502/);
  await people.signIn();
  await opened(page, shell, '/harbour/ships/7');
  await apps.areAt('harbour', '/harbour/ships/7');

  await apps.answers('harbour', 'not');
  await page.evaluate(() => {
    const frame = document.querySelector<HTMLIFrameElement>('[data-testid="shell.frame.harbour"]')!;
    const inside = frame.contentWindow!;
    inside.addEventListener('pagehide', () => {
      frame.dataset.asItLeft = getComputedStyle(frame).visibility;
      // Its last words, which come after it: a dialog, under which the page would be dimmed.
      Array.from(inside.document.querySelectorAll('button')).find(({ textContent }) => textContent === 'Cast off')!.click();
    });
    inside.location.reload();
  });
  await expect(apps.harbour.inside.getByText('502 Bad Gateway')).toBeAttached();
  // Before the browser can have drawn the page that came.
  await expect(apps.harbour.element).toHaveAttribute('data-as-it-left', 'hidden');
  await expect(apps.harbour.element).toHaveCSS('visibility', 'hidden');
  await expect(apps.noAnswer).toHaveCount(0);

  await page.clock.runFor(5000);
  await expect(apps.noAnswer).toContainText('Harbour doesn’t answer');
  await expect(apps.harbour.element).toHaveCSS('visibility', 'hidden');
  const asked = page.waitForResponse((response) => response.url().endsWith('/ui/harbour/ships/7'));
  await page.clock.runFor(1000);
  expect((await asked).status()).toBe(502);
  await apps.entry('Charts').click();
  await expect(page).toHaveURL('/harbour/charts');
  await expect(apps.noAnswer).toBeVisible();

  await apps.answers('harbour', 'well');
  await page.clock.runFor(5000);
  await apps.areAt('harbour', '/harbour/charts');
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

test('one whose page is there while its files are on their way, as over a slow line, is not said to, and opens as they come', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await apps.answers('harbour', 'halfway');
  await people.signIn();
  await opened(page, shell, '/harbour');
  await expect(apps.harbour.inside.locator('#root:empty')).toBeAttached();
  await page.clock.runFor(29_000);
  await expect(apps.noAnswer).toHaveCount(0);
  await expect(apps.harbour.element).toHaveCSS('visibility', 'hidden');

  await apps.answers('harbour', 'well');
  await apps.areAt('harbour', '/harbour');
  await page.clock.runFor(60_000);
  await expect(apps.noAnswer).toHaveCount(0);
  await expect(apps.harbour.name).toBeVisible();
});

test('one that is loaded again in its frame is not asked anew either while its page loads there', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await opened(page, shell, '/harbour');
  await apps.areAt('harbour', '/harbour');
  let asked = 0;
  page.on('request', (request) => {
    if (new URL(request.url()).pathname === '/ui/harbour/') asked += 1;
  });
  await apps.answers('harbour', 'halfway');
  await apps.harbour.inside.locator(':root').evaluate(() => location.reload());
  await expect(apps.harbour.inside.locator('#root:empty')).toBeAttached();
  await page.clock.runFor(5000);
  await expect(apps.noAnswer).toHaveCount(0);
  // Its files never come, for all that the page knows.
  await page.clock.runFor(25_000);
  await expect(apps.noAnswer).toBeVisible();
  await page.clock.runFor(20_000);

  await apps.answers('harbour', 'well');
  await apps.areAt('harbour', '/harbour');
  await expect(apps.noAnswer).toHaveCount(0);
  expect(asked).toBe(1);
});

for (const [what, answers, wait] of [
  ['whose page never comes', 'late', 5000],
  ['whose page comes and its files never do', 'halfway', 30_000],
] as const) {
  test(`one ${what} is asked anew half a minute after it was said not to answer`, { tag: '@flow' }, async ({ page, people, shell, apps }) => {
    await apps.answers('harbour', answers);
    await people.signIn();
    await opened(page, shell, '/harbour');
    if (answers === 'halfway') await expect(apps.harbour.inside.locator('#root:empty')).toBeAttached();
    await page.clock.runFor(wait);
    await expect(apps.noAnswer).toBeVisible();
    const again = page.waitForRequest((request) => new URL(request.url()).pathname === '/ui/harbour/');
    await page.clock.runFor(30_000);
    await again;
    await apps.answers('harbour', 'well');
    await expect(apps.harbour.name).toBeVisible();
  });
}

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
