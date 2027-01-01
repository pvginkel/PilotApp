/**
 * The address bar and the browser's history through the moves of an app in its frame, with the real shell and the
 * tests' tiny app, which moves by the calls of today's app (../tiny-app/history.ts). What crosses in between is
 * races.spec.ts's, a press on an entry entries.spec.ts's, and what each word does by itself is the unit tests' of
 * src/lib/address.ts and of apps/core/libs/frame.
 */

import type { Page } from '@playwright/test';
import { expect, test } from '../support/fixtures';

const PHONE = { width: 390, height: 844 };

const entries = (page: Page) => page.evaluate(() => history.length);

test('every move in a frame, Back and forward through two apps, and a link from one to the other have one address', { tag: ['@core', '@flow'] }, async ({ page, people, shell, apps }) => {
  const asked: string[] = [];
  page.on('request', (request) => {
    const { pathname } = new URL(request.url());
    if (pathname.startsWith('/api/') || pathname.startsWith('/ui/')) asked.push(pathname);
  });
  await people.signIn();
  await shell.open('/harbour');
  await shell.hasReadWhatStands();
  await apps.areAt('harbour', '/harbour');
  await expect(apps.harbour.link('Ship 8')).toHaveAttribute('href', '/harbour/ships/8');
  const before = await entries(page);
  await apps.harbour.link('Ship 8').click();
  await apps.areAt('harbour', '/harbour/ships/8');
  await expect(apps.harbour.came).toHaveText('moved at 1, loaded at 0');
  await expect(apps.entry('Ships')).toHaveAttribute('aria-current', 'page');

  const loaded = asked.length;
  await apps.harbour.link('Elsewhere').click();
  await apps.areAt('lighthouse', '/lighthouse/lamp?by=night#log/{a}');
  await expect(apps.lighthouse.came).toHaveText('moved at 2, loaded at 0');
  await expect(apps.harbour.address).toHaveText('/harbour/ships/8');
  // Its page alone: nobody is asked what the link leads to. An app reads its version whenever it hears of the stream.
  expect(asked.slice(loaded).filter((path) => !/\/assets\/|\/version\.json$/.test(path))).toEqual(['/ui/lighthouse/lamp']);

  await apps.lighthouse.link('Elsewhere').click();
  await apps.areAt('harbour', '/harbour/ships/9');
  expect(await entries(page)).toBe(before + 3);
  // The app's own arrow leads to another app as the browser's does.
  await apps.harbour.button('Back').click();
  await apps.areAt('lighthouse', '/lighthouse/lamp?by=night#log/{a}');
  await expect(apps.lighthouse.came).toHaveText('returned at 2, loaded at 0');
  for (const [app, href, at] of [
    ['harbour', '/harbour/ships/8', 1],
    ['harbour', '/harbour', 0],
  ] as const) {
    await page.goBack();
    await apps.areAt(app, href);
    await expect(apps[app].came).toHaveText(`returned at ${at}, loaded at 0`);
  }
  await page.goForward();
  await apps.areAt('harbour', '/harbour/ships/8');
  await page.goForward();
  await apps.areAt('lighthouse', '/lighthouse/lamp?by=night#log/{a}');
  expect(await entries(page)).toBe(before + 3);
  expect(asked.filter((path) => path.startsWith('/ui/') && !path.includes('/assets/'))).toEqual(['/ui/harbour/', '/ui/lighthouse/lamp']);
});

test('a note is kept with its entry, through Back, F5 and a page of another’s, and can be another in the same place', { tag: '@persist' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  const deep = '/harbour/ships/a%20ship?q=a+b#log/{a}/%7Bb%7D';
  await shell.open(deep);
  await expect(apps.harbour.came).toHaveText('opened at 0, loaded at 0');
  const before = await entries(page);

  // A second entry at the address, over the first.
  await apps.harbour.button('Open the picker').click();
  await expect(apps.harbour.note).toHaveText('{"over":1,"picker":true}');
  await apps.harbour.button('Keep the tab').click();
  await expect(apps.harbour.note).toHaveText('{"over":1,"picker":true,"tab":"log"}');
  await apps.areAt('harbour', deep);
  expect(await entries(page)).toBe(before + 1);

  await page.reload();
  await apps.areAt('harbour', deep);
  await expect(apps.harbour.note).toHaveText('{"over":1,"picker":true,"tab":"log"}');
  await expect(apps.harbour.came).toHaveText('reloaded at 1, loaded at 1');

  await page.goto('/logo.png');
  await page.goBack();
  await apps.areAt('harbour', deep);
  await expect(apps.harbour.note).toHaveText('{"over":1,"picker":true,"tab":"log"}');
  await expect(apps.harbour.came).toHaveText('returned at 1, loaded at 1');

  await apps.harbour.button('Back').click();
  await expect(apps.harbour.note).toHaveText('{}');
  await expect(apps.harbour.came).toHaveText('returned at 0, loaded at 1');
  await apps.areAt('harbour', deep);
});

test('a note of 200 kB comes back whole, to a frame that was hidden and after F5', { tag: '@persist' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  await apps.harbour.button('Open the log').click();
  await expect(apps.harbour.note).toHaveText('{"log":"whole"}');
  await apps.areAt('harbour', '/harbour/log');
  expect(await page.evaluate(() => JSON.stringify(history.state).length)).toBeGreaterThan(200_000);

  await apps.entry('Lighthouse').click();
  await apps.areAt('lighthouse', '/lighthouse');
  await apps.harbour.press('Ship 8');
  await expect(apps.harbour.note).toHaveText('{"over":1}');
  await page.goBack();
  await apps.areAt('harbour', '/harbour/log');
  await expect(apps.harbour.note).toHaveText('{"log":"whole"}');

  await page.reload();
  await apps.areAt('harbour', '/harbour/log');
  await expect(apps.harbour.note).toHaveText('{"log":"whole"}');
});

test('several entries back in one go lead to the one entry, where the app then does what it went for', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  const before = await entries(page);
  await apps.harbour.link('Ship 8').click();
  await apps.harbour.button('Open the picker').click();
  await expect(apps.harbour.note).toHaveText('{"over":2,"picker":true}');

  await apps.harbour.button('Ship 6 instead').click();
  await apps.areAt('harbour', '/harbour/ships/6');
  await expect(apps.harbour.note).toHaveText('{"tab":"instead"}');
  await expect(apps.harbour.came).toHaveText('moved at 0, loaded at 0');
  expect(await entries(page)).toBe(before + 2);

  await page.goForward();
  await apps.areAt('harbour', '/harbour/ships/8');
  await expect(apps.harbour.note).toHaveText('{"over":1}');
});

test('on a phone the home is put under an address that was opened cold, and one that is typed into the open page has none', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await page.setViewportSize(PHONE);
  await people.signIn();
  await page.goto('/logo.png');
  const before = await entries(page);
  await shell.open('/harbour/ships/7#log/{a}');
  await expect(apps.harbour.note).toHaveText('{"overList":true}');
  await apps.areAt('harbour', '/harbour/ships/7#log/{a}');
  await expect(apps.harbour.came).toHaveText('moved at 2, loaded at 0');
  expect(await entries(page)).toBe(before + 3);

  // As the browser adds an address that is typed over another of the same page.
  await page.evaluate(() => {
    location.hash = '#typed';
  });
  await apps.areAt('harbour', '/harbour/ships/7#typed');
  await expect(apps.harbour.came).toHaveText('typed at 3, loaded at 0');
  await expect(apps.harbour.note).toHaveText('{}');

  await page.goBack();
  await apps.areAt('harbour', '/harbour/ships/7#log/{a}');
  await page.goBack();
  await apps.areAt('harbour', '/harbour/ships');
  await expect(apps.harbour.note).toHaveText('{"overHome":true}');
  await page.goBack();
  await apps.areAt('harbour', '/harbour');
  await expect(apps.harbour.note).toHaveText('{}');
});

test('an app that moves while it is hidden changes neither the address nor the history, and is back at its place as it is shown', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  await apps.harbour.button('Open the picker').click();
  await expect(apps.harbour.note).toHaveText('{"over":1,"picker":true}');
  await apps.entry('Lighthouse').click();
  await apps.areAt('lighthouse', '/lighthouse');
  await expect(apps.harbour.shown).toHaveText('hidden');
  const before = await entries(page);

  for (const control of ['Ship 8', 'Keep the tab', 'Elsewhere', 'Back']) await apps.harbour.press(control);
  await expect(apps.harbour.address).toHaveText('/harbour/ships/8');
  // One that the shell takes comes after all of those.
  await apps.lighthouse.link('Ship 8').click();
  await apps.areAt('lighthouse', '/lighthouse/ships/8');
  expect(await entries(page)).toBe(before + 1);

  await page.goBack();
  await apps.areAt('lighthouse', '/lighthouse');
  await page.goBack();
  await apps.areAt('harbour', '/harbour');
  await expect(apps.harbour.note).toHaveText('{"over":1,"picker":true}');
});
