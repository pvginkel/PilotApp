/**
 * The apps in their frames under the shell, with the real Core, by the tests' tiny app, which is two of them: each
 * frame made once and kept, shown and hidden, at the size of the window whatever the UI's is, and at the address asked
 * for. What an app does wrong is no-answer.spec.ts's, what the navigation looks like
 * src/components/shell/entries.browser.test.tsx's, and which address is whose src/lib/apps.test.ts's.
 */

import type { Page } from '@playwright/test';
import { expect, test } from '../support/fixtures';

const DESK = { width: 1280, height: 720 };
const PHONE = { width: 390, height: 844 };

/** The pages that the frames load from here on, by their paths. */
function framesLoaded(page: Page): string[] {
  const loaded: string[] = [];
  page.on('request', (request) => {
    if (request.isNavigationRequest() && request.frame() !== page.mainFrame()) loaded.push(new URL(request.url()).pathname);
  });
  return loaded;
}

test('the bare address leads to the first entry, and each app stays in its frame as it was left', { tag: ['@core', '@flow'] }, async ({ page, people, shell, apps }) => {
  const loaded = framesLoaded(page);
  await people.signIn();
  await shell.open('/#log/{a}/%7Bb%7D%2012');
  await expect(apps.harbour.address).toHaveText('/harbour#log/{a}/%7Bb%7D%2012');
  await expect(page).toHaveURL('/harbour#log/{a}/%7Bb%7D%2012');
  await expect(apps.harbour.shown).toHaveText('shown');
  await expect(apps.entry('Harbour')).toHaveAttribute('aria-current', 'page');
  await apps.harbour.words.fill('Rain at noon');

  await apps.entry('Lighthouse').click();
  await expect(apps.lighthouse.name).toBeVisible();
  await expect(page).toHaveURL('/lighthouse');
  await expect(apps.harbour.element).toHaveCSS('display', 'none');
  await expect(apps.harbour.shown).toHaveText('hidden');
  await expect(apps.entry('Lighthouse')).toHaveAttribute('aria-current', 'page');

  await page.goBack();
  await expect(apps.harbour.name).toBeVisible();
  await expect(apps.harbour.shown).toHaveText('shown');
  await expect(apps.harbour.words).toHaveValue('Rain at noon');
  await expect(apps.lighthouse.element).toHaveCSS('display', 'none');
  await expect(apps.lighthouse.shown).toHaveText('hidden');
  expect(loaded).toEqual(['/ui/harbour/', '/ui/lighthouse/']);
});

test('a frame begins at the address asked for, as it was written, and adds nothing to the browser’s history', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await page.goto('/logo.png');
  const before = await page.evaluate(() => history.length);
  const rest = '/ships/a%20ship/%7B7%7D?q=a+b&n=1&c=%C3%A9#log/{a}/%7Bb%7D';
  await shell.open(`/harbour${rest}`);
  await expect(apps.harbour.address).toHaveText(`/harbour${rest}`);
  await expect(apps.harbour.element).toHaveAttribute('src', `/ui/harbour${rest}`);
  expect(page.url().endsWith(`/harbour${rest}`)).toBe(true);
  expect(await page.evaluate(() => history.length)).toBe(before + 1);
  await expect(apps.entry('Ships')).toHaveAttribute('aria-current', 'page');
});

test('what is typed while another app shows lands in no field of a hidden one', { tag: '@platform' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  await apps.harbour.words.fill('Rain');
  // Back leaves the focus in the field, where a press on an entry would take it out.
  await apps.entry('Lighthouse').click();
  await expect(apps.lighthouse.name).toBeVisible();
  await apps.entry('Harbour').click();
  await expect(apps.harbour.name).toBeVisible();
  await apps.harbour.words.focus();
  await page.goBack();
  await expect(apps.lighthouse.name).toBeVisible();
  await page.keyboard.type(' and wind');
  await apps.entry('Harbour').click();
  await expect(apps.harbour.words).toHaveValue('Rain');
});

test('an app whose page comes once another app shows is made at the window’s size, and hears that it is hidden', { tag: '@platform' }, async ({ page, people, shell, apps }) => {
  await apps.answers('lighthouse', 'late');
  await people.signIn();
  await shell.open('/harbour');
  await expect(apps.harbour.name).toBeVisible();
  await apps.entry('Lighthouse').click();
  await expect(page).toHaveURL('/lighthouse');
  await apps.entry('Harbour').click();
  await expect(apps.harbour.name).toBeVisible();
  await expect(apps.lighthouse.element).toHaveCSS('visibility', 'hidden');

  await apps.answers('lighthouse', 'well');
  await expect(apps.lighthouse.shown).toHaveText('hidden');
  await expect(apps.lighthouse.element).toHaveCSS('display', 'none');
  await expect(apps.lighthouse.screen).toHaveText(`not on a phone, ${DESK.width} wide at first`);
  await expect(apps.harbour.name).toBeVisible();
});

test('the UI’s size is each page’s own to set, so that a frame has it once, and a frame is on a phone where the shell is', { tag: '@platform' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  await expect(apps.harbour.name).toBeVisible();
  const root = page.locator(':root');
  const inFrame = () => apps.harbour.inside.locator(':root').evaluate(() => ({ width: innerWidth, zoom: getComputedStyle(document.documentElement).zoom }));
  // At its second step, 100 %.
  const { height: fieldHeight } = (await apps.harbour.words.boundingBox())!;
  for (const step of [0, 1, 2, 3, 4]) {
    await shell.user.click();
    await shell.size.fill(String(step));
    await page.keyboard.press('Escape');
    const bar = (await shell.topBar.boundingBox())!;
    expect(bar.height).toBeCloseTo((56 * (29 + step)) / 30, 0);
    await expect(root).toHaveCSS('zoom', '1');
    const zoom = (29 + step) / 30;
    await expect.poll(async () => Number((await inFrame()).zoom)).toBeCloseTo(zoom, 4);
    expect((await inFrame()).width).toBe(DESK.width);
    expect((await apps.harbour.words.boundingBox())!.height).toBeCloseTo(fieldHeight * zoom, 0);
    const frame = (await apps.harbour.element.boundingBox())!;
    expect(frame.x + frame.width).toBe(DESK.width);
    expect(frame.y + frame.height).toBeCloseTo(DESK.height, 0);

    // Each side of the width at which a phone begins.
    await page.setViewportSize({ width: 743, height: 800 });
    await expect(shell.topBar).toHaveCount(0);
    await expect(apps.tabs).toBeVisible();
    await expect(apps.harbour.screen).toHaveText(/^on a phone/);
    await page.setViewportSize({ width: 744, height: 800 });
    await expect(shell.topBar).toBeVisible();
    await expect(apps.harbour.screen).toHaveText(/^not on a phone/);
    await page.setViewportSize(DESK);
  }
});

test('on a phone the navigation is the tab line at the foot, under the app, which fills the rest', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await page.setViewportSize(PHONE);
  await people.signIn();
  await shell.open('/harbour/ships');
  await expect(apps.harbour.screen).toHaveText(`on a phone, ${PHONE.width} wide at first`);
  await expect(apps.tab('Ships')).toHaveAttribute('aria-selected', 'true');
  await expect(apps.tab('Charts')).toHaveCount(0);
  const frame = (await apps.harbour.element.boundingBox())!;
  const tabs = (await apps.tabs.boundingBox())!;
  expect(frame).toMatchObject({ x: 0, y: 0, width: PHONE.width });
  expect(tabs.y).toBeCloseTo(frame.height, 0);
  expect(tabs.y + tabs.height).toBeCloseTo(PHONE.height, 0);

  await apps.tab('Lighthouse').click();
  await expect(page).toHaveURL('/lighthouse');
  await expect(apps.lighthouse.name).toBeVisible();
  await expect(apps.tab('Lighthouse')).toHaveAttribute('aria-selected', 'true');
});

test('an address that is nobody’s says so, over no app, with the navigation there', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbours');
  await expect(apps.screen).toHaveText('Not Found');
  await expect(apps.harbour.element).toHaveCount(0);
  await page.setViewportSize(PHONE);
  await expect(apps.tabs).toBeVisible();
  await expect(apps.tabs.locator('[aria-selected="true"]')).toHaveCount(0);

  await apps.tab('Harbour').click();
  await expect(apps.harbour.name).toBeVisible();
  await expect(apps.screen.getByText('Not Found')).toHaveCount(0);
  await page.goBack();
  await expect(apps.screen.getByText('Not Found')).toBeVisible();
  await expect(apps.harbour.element).toHaveCSS('display', 'none');
  await expect(apps.harbour.shown).toHaveText('hidden');
});

test('a page of an app that is opened by itself comes to the same address under the shell', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await page.goto('/ui/harbour/ships/7?wind=W#log/{a}/%7Bb%7D');
  await expect(shell.topBar).toBeVisible();
  await expect(apps.harbour.address).toHaveText('/harbour/ships/7?wind=W#log/{a}/%7Bb%7D');
  expect(page.url().endsWith('/harbour/ships/7?wind=W#log/{a}/%7Bb%7D')).toBe(true);
});

test.describe('A plain link in a frame, which no router takes,', () => {
  test('leads the one shell to an address of the same app’s, with the app in its frame again', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
    await people.signIn();
    await shell.open('/harbour');
    await apps.harbour.link('Ship 7').click();
    await expect(apps.harbour.address).toHaveText('/harbour/ships/7');
    await expect(page).toHaveURL('/harbour/ships/7');
    await expect(page.getByTestId('app-shell.topbar')).toHaveCount(1);
    expect(page.frames()).toHaveLength(2);

    await page.goBack();
    await expect(page).toHaveURL('/harbour');
  });

  test('leads it to another app’s too', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
    await people.signIn();
    await shell.open('/harbour');
    await apps.harbour.link('The lamp').click();
    await expect(apps.lighthouse.address).toHaveText('/lighthouse/lamp');
    await expect(page).toHaveURL('/lighthouse/lamp');
    await expect(apps.harbour.shown).toHaveText('hidden');

    await page.goBack();
    await expect(page).toHaveURL('/harbour');
    await expect(apps.harbour.name).toBeVisible();
    await expect(apps.harbour.shown).toHaveText('shown');
  });
});

test('a plain link whose page comes once another app shows leads nowhere, and the app is back in its frame', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour/ships');
  await apps.harbour.words.fill('Rain');
  await apps.entry('Lighthouse').click();
  await expect(apps.harbour.shown).toHaveText('hidden');
  await apps.harbour.inside.getByText('The lamp').evaluate((link: HTMLAnchorElement) => link.click());

  await expect(apps.harbour.words).toHaveValue('');
  await expect(apps.harbour.shown).toHaveText('hidden');
  await expect(apps.harbour.screen).toHaveText(`not on a phone, ${DESK.width} wide at first`);
  await expect(page).toHaveURL('/lighthouse');
  await apps.entry('Harbour').click();
  await expect(apps.harbour.name).toBeVisible();
});

test('the worker’s Core has the same list of the apps as its shell', { tag: '@wire' }, async ({ backendLogs }) => {
  const log = backendLogs.getBufferedLines().join('\n');
  expect(log).toMatch(/client_settings += .*HARBOUR_CLIENT_ID/);
  expect(log).not.toContain('PROJECTS_CLIENT_ID');
});
