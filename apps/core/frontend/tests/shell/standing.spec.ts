/**
 * What Core has of the apps, on the page (F125, F175.4), with the real Core and the tests' harbour, whose backend sends it
 * both: the dot at an entry of the navigation while a person has a badge, and the conditions of the gold bar. Each is
 * there from the page's load, whichever screen shows and with no frame of its app's made, and comes and goes with no
 * reload. How they look is src/components/shell/entries.browser.test.tsx's and gold-bar.browser.test.tsx's, and what
 * Core makes of a list its own backend's tests/api/test_badges.py's and test_conditions.py's.
 */

import type { Page } from '@playwright/test';
import { expect, test } from '../support/fixtures';
import { fog } from '../support/weather';

const PHONE = { width: 390, height: 844 };
const STANDS = 'the stream stands';

// By the clock of the browser, whichever zone that has.
const FOG = /^Fog in the harbour since 20 Oct, \d\d:00$/;
const STORM = /^A storm since 20 Oct, \d\d:00$/;
const storm = () => fog({ key: 'storm', weight: 30, icon: 'octagon-pause', words: 'A storm', title: 'A storm has been over the harbour' });

/** What Core has for the signed-in person now, as it answers any page: the entries with a dot, and the conditions' keys. */
async function atCore(page: Page) {
  const read = async (what: string) => (await page.request.get(`/api/core/ui/${what}`)).json();
  const [{ entries }, { conditions }] = (await Promise.all([read('badges'), read('conditions')])) as [{ entries: string[] }, { conditions: { key: string }[] }];
  return [...entries, ...conditions.map(({ key }) => key)];
}

test('a dot stands at the entry of an app that has a badge for the person, from the page’s load and with no frame of the app’s, and goes with the badge', { tag: ['@core', '@live'] }, async ({ page, people, shell, apps }) => {
  const { handle } = await people.signIn();
  await apps.leaveAMessage(handle!);
  await expect.poll(() => atCore(page)).toEqual(['harbour']);
  await shell.open('/lighthouse');
  await expect(apps.lighthouse.stream).toHaveText(STANDS);
  await expect(apps.dot('Harbour')).toHaveAccessibleName('a message unread');
  await expect(apps.entries.getByRole('img')).toHaveCount(1);
  await expect(apps.harbour.element).toHaveCount(0);

  await apps.takeTheMessage(handle!);
  await expect(apps.dot('Harbour')).toHaveCount(0);
  await page.setViewportSize(PHONE);
  await expect(apps.tab('Harbour')).toBeVisible();
  await apps.leaveAMessage(handle!);
  await expect(apps.tab('Harbour, a message unread')).toBeVisible();
  await expect(apps.harbour.element).toHaveCount(0);
});

test('only the app clears its dot, as it hears that it is shown', { tag: '@live' }, async ({ page, people, shell, apps }) => {
  const { handle } = await people.signIn();
  await apps.leaveAMessage(handle!);
  await shell.open('/lighthouse');
  await expect(apps.dot('Harbour')).toBeVisible();

  // Neither the press on the entry does it, nor that the app shows, which says nothing of its messages there.
  await apps.entry('Harbour').click();
  await apps.areAt('harbour', '/harbour');
  await expect(apps.dot('Harbour')).toBeVisible();
  await apps.harbour.link('Messages').click();
  await expect(apps.dot('Harbour')).toHaveCount(0);

  await apps.leaveAMessage(handle!);
  await expect(apps.dot('Harbour')).toBeVisible();
  await apps.entry('Lighthouse').click();
  await apps.areAt('lighthouse', '/lighthouse');
  await expect(apps.dot('Harbour')).toBeVisible();
  await apps.entry('Harbour').click();
  await apps.areAt('harbour', '/harbour/messages');
  await expect(apps.dot('Harbour')).toHaveCount(0);
  expect(await atCore(page)).toEqual([]);
});

test('the gold bar has the conditions on every screen, the heaviest first, from the page’s load, and they come and go with no reload', { tag: ['@core', '@live'] }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await apps.haveWeather(fog());
  await expect.poll(() => atCore(page)).toEqual(['fog']);
  await shell.open('/lighthouse');
  await expect(shell.goldBadges).toHaveText([FOG]);
  await expect(shell.goldBadges).toHaveAttribute('title', /^The harbour has been in fog since 20 Oct, \d\d:00\. The mole was seen last at 20 Oct, \d\d:20\. No ship sails\.$/);

  await apps.haveWeather(fog(), storm());
  await expect(shell.goldBadges).toHaveText([STORM, FOG]);
  await apps.entry('Harbour').click();
  await apps.areAt('harbour', '/harbour');
  await expect(shell.goldBadges).toHaveText([STORM, FOG]);

  // On a phone a line each, over the app's page and over one of the shell's own.
  await page.setViewportSize(PHONE);
  await expect(shell.goldLines).toHaveText(['A storm', 'Fog in the harbour']);
  await expect(shell.goldBadges).toHaveCount(0);
  await apps.harbour.button('Open the log').click();
  await apps.areAt('harbour', '/harbour/log');
  await expect(shell.goldLines).toHaveCount(2);
  await shell.open('/nowhere');
  await expect(shell.goldLines).toHaveText(['A storm', 'Fog in the harbour']);

  await apps.haveWeather(storm());
  await expect(shell.goldLines).toHaveText(['A storm']);
  await apps.haveWeather();
  await expect(shell.goldLines).toHaveCount(0);
});

test('what changed while the page had no stream is there once it is back', { tag: '@live' }, async ({ page, people, shell, apps, outage }) => {
  const { handle } = await people.signIn();
  await shell.open('/lighthouse');
  await expect(apps.lighthouse.stream).toHaveText(STANDS);
  await outage.drop();
  await expect(apps.lighthouse.stream).toHaveText('no stream');

  await apps.leaveAMessage(handle!);
  await apps.haveWeather(fog());
  await expect.poll(() => atCore(page)).toEqual(['harbour', 'fog']);
  await expect(apps.dot('Harbour')).toHaveCount(0);
  await expect(shell.goldBadges).toHaveCount(0);
  await outage.end();
  await expect(apps.dot('Harbour')).toBeVisible();
  await expect(shell.goldBadges).toHaveText([FOG]);
});

test('a page that gets no stream as it opens has them none the less, and what changed since once it has one', { tag: '@live' }, async ({ page, people, shell, apps, outage }) => {
  const { handle } = await people.signIn();
  await apps.leaveAMessage(handle!);
  await apps.haveWeather(fog());
  await expect.poll(() => atCore(page)).toEqual(['harbour', 'fog']);
  await outage.drop();
  await shell.open('/lighthouse');
  await expect(apps.dot('Harbour')).toBeVisible();
  await expect(shell.goldBadges).toHaveText([FOG]);

  await apps.takeTheMessage(handle!);
  await apps.haveWeather(storm());
  await expect.poll(() => atCore(page)).toEqual(['storm']);
  await outage.end();
  await expect(apps.dot('Harbour')).toHaveCount(0);
  await expect(shell.goldBadges).toHaveText([STORM]);
});
