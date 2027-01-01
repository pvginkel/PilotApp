/**
 * What is loaded again and when, with the real shell, a real Core and the tests' tiny app in its frames: an app's page
 * alone for a new version of the app, and the whole page for a newer one of its own or for an app that it doesn't fit,
 * each once that takes nothing from the person. What of a page holds one back is src/lib/reload-hold.browser.test.tsx's,
 * when it is looked at src/hooks/use-owed-reload.browser.test.tsx's, and that one version has the page loaded again once
 * src/lib/page-reload.browser.test.ts's.
 *
 * Each app and the page itself look for a newer version as the stream is back, which ends as the harbour's backend does.
 */

import type { Page } from '@playwright/test';
import type { UiStateTestEvent } from '@/lib/test/test-events';
import { expect, test } from '../support/fixtures';
import { expectConsoleError, waitTestEvent } from '../support/helpers';

const DESK = { width: 1280, height: 720 };

/** The reload of the page, or of an app's, is held back for this reason now. */
const held = (page: Page, of: 'page' | 'harbour', hold: 'words' | 'saving' | 'focus') =>
  waitTestEvent<UiStateTestEvent>(page, 'ui_state', ({ scope, metadata }) => scope === 'shell.reload' && metadata?.of === of && metadata.held === hold);

/** How often the whole page was loaded, and each app's in a frame, from here on. */
function loads(page: Page) {
  const counted = { page: 0, harbour: 0, lighthouse: 0 };
  page.on('request', (request) => {
    if (!request.isNavigationRequest()) return;
    const [, , app] = new URL(request.url()).pathname.split('/');
    if (request.frame() === page.mainFrame()) counted.page += 1;
    else if (app === 'harbour' || app === 'lighthouse') counted[app] += 1;
  });
  return counted;
}

test.describe('A new version of an app', () => {
  test('has its frame alone loaded again, at its place, once its words are gone, nothing is being saved and nobody types', { tag: ['@core', '@flow'] }, async ({ page, people, shell, apps }) => {
    const { harbour, lighthouse } = apps;
    await people.signIn();
    await shell.open('/lighthouse');
    await lighthouse.words.fill('Fog');
    await apps.entry('Harbour').click();
    await harbour.link('Ship 8').click();
    await harbour.button('Keep the tab').click();
    await apps.areAt('harbour', '/harbour/ships/8');
    const note = await harbour.note.textContent();
    expect(note).toContain('"tab":"log"');
    const entries = await page.evaluate(() => history.length);
    await harbour.button('Let the crane lift one').click();
    await harbour.words.fill('Rain');
    const loaded = loads(page);

    const version = await apps.release('harbour');
    await apps.roll();
    await held(page, 'harbour', 'words');
    await harbour.words.clear();
    await held(page, 'harbour', 'saving');
    await harbour.press('Set it down');
    await held(page, 'harbour', 'focus');
    await expect(harbour.version).not.toHaveText(version);
    await harbour.words.press('Tab');

    await expect(harbour.version).toHaveText(version);
    await apps.areAt('harbour', '/harbour/ships/8');
    await expect(harbour.note).toHaveText(note!);
    await expect(harbour.came).toHaveText(/^reloaded at 2, loaded at 0$/);
    await expect(harbour.element).toHaveAttribute('src', '/ui/harbour/ships/8');
    expect(await page.evaluate(() => history.length)).toBe(entries);
    await page.goBack();
    await apps.areAt('harbour', '/harbour');
    await page.goBack();
    await apps.areAt('lighthouse', '/lighthouse');
    await expect(lighthouse.words).toHaveValue('Fog');
    expect(loaded).toEqual({ page: 0, harbour: 1, lighthouse: 0 });
  });

  test('has one that is out of view loaded again there, at its size, and waits for somebody who types in another app', { tag: '@platform' }, async ({ page, people, shell, apps }) => {
    const { harbour, lighthouse } = apps;
    await people.signIn();
    await shell.open('/harbour/ships/7');
    await expect(harbour.name).toBeVisible();
    await apps.entry('Lighthouse').click();
    await lighthouse.words.click();
    await page.keyboard.type('Fog');
    const loaded = loads(page);

    const version = await apps.release('harbour');
    await apps.roll();
    await held(page, 'harbour', 'focus');
    await page.keyboard.type(' at sea');
    await lighthouse.words.press('Tab');

    await expect(harbour.version).toHaveText(version);
    await expect(harbour.element).toHaveCSS('display', 'none');
    await expect(harbour.shown).toHaveText('hidden');
    await expect(harbour.screen).toHaveText(`not on a phone, ${DESK.width} wide at first`);
    await expect(lighthouse.words).toHaveValue('Fog at sea');
    await expect(page).toHaveURL('/lighthouse');
    await page.goBack();
    await apps.areAt('harbour', '/harbour/ships/7');
    expect(loaded).toEqual({ page: 0, harbour: 1, lighthouse: 0 });
  });
});

test('a newer version of the page has all of it loaded again, once no app would lose words, and never again for the same', { tag: ['@live'] }, async ({ page, people, shell, apps, pageServer }) => {
  const { harbour, lighthouse } = apps;
  await people.signIn();
  await shell.open('/harbour/ships/7');
  await harbour.words.fill('Rain');
  await apps.entry('Lighthouse').click();
  await expect(lighthouse.name).toBeVisible();
  const loaded = loads(page);

  await pageServer.release();
  await apps.roll();
  await held(page, 'page', 'words');
  await page.goBack();
  await harbour.words.clear();
  await held(page, 'page', 'focus');
  expect(loaded.page).toBe(0);
  await harbour.words.press('Tab');

  await expect.poll(() => loaded).toEqual({ page: 1, harbour: 1, lighthouse: 0 });
  await apps.areAt('harbour', '/harbour/ships/7');
  await expect(harbour.stream).toHaveText('the stream stands');

  // The page that came is no newer, which it finds each time its stream is back.
  const asked = page.waitForResponse((response) => new URL(response.url()).pathname === '/version.json');
  await apps.roll();
  await (await asked).finished();
  await apps.entry('Lighthouse').click();
  await apps.areAt('lighthouse', '/lighthouse');
  expect(loaded).toEqual({ page: 1, harbour: 1, lighthouse: 1 });
});

test('a newer version of the page waits while the page writes something that holds no press, as Sign out taking the browser off the notifications', { tag: '@flow' }, async ({ page, people, shell, apps, device, pageServer }) => {
  await expectConsoleError(page, /502/);
  await device.hasSubscription('https://push.example/ada');
  await people.signIn();
  await shell.open('/harbour');
  await apps.areAt('harbour', '/harbour');
  await apps.answers('projects', 'late');
  const loaded = loads(page);
  const deleting = page.waitForRequest((request) => request.method() === 'DELETE');
  await shell.user.click();
  await shell.signOut.click();
  await deleting;

  await pageServer.release();
  await apps.roll();
  await held(page, 'page', 'saving');
  expect(loaded.page).toBe(0);
  await apps.answers('projects', 'not');
  await expect.poll(() => loaded.page).toBe(1);
  await apps.areAt('harbour', '/harbour');
});

test.describe('An app that says things of another version', () => {
  test('has the page loaded again once, then counts as one that doesn’t answer, and opens as it fits', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
    await page.clock.install();
    await apps.answers('harbour', 'strangely');
    await people.signIn();
    const loaded = loads(page);
    await shell.open('/harbour/ships/7');
    await expect(apps.noAnswer).toContainText('Harbour doesn’t answer');
    expect(loaded.page).toBe(2);

    // It is asked for again and again, and the page stays.
    const asked = loaded.harbour;
    await expect(async () => {
      await page.clock.runFor(5000);
      expect(loaded.harbour).toBeGreaterThan(asked + 1);
    }).toPass();
    await expect(apps.noAnswer).toBeVisible();
    await apps.entry('Lighthouse').click();
    await apps.areAt('lighthouse', '/lighthouse');

    await apps.answers('harbour', 'well');
    await page.goBack();
    await page.clock.runFor(5000);
    await apps.areAt('harbour', '/harbour/ships/7');
    await expect(apps.noAnswer).toHaveCount(0);
    expect(loaded.page).toBe(2);
  });

  test('waits with that for somebody who types in another app, and needs it no more where it fits by then', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
    const { harbour, lighthouse } = apps;
    await page.clock.install();
    await people.signIn();
    await shell.open('/lighthouse');
    await lighthouse.words.fill('Fog');
    const loaded = loads(page);
    await apps.answers('harbour', 'strangely');
    await apps.entry('Harbour').click();
    await held(page, 'page', 'words');
    await page.clock.runFor(5000);
    await expect(apps.noAnswer).toBeVisible();

    await apps.answers('harbour', 'well');
    await page.clock.runFor(5000);
    await expect(harbour.name).toBeVisible();
    await page.goBack();
    await lighthouse.words.clear();
    await lighthouse.words.press('Tab');
    await page.clock.runFor(5000);
    await apps.entry('Harbour').click();
    await apps.areAt('harbour', '/harbour');
    expect(loaded.page).toBe(0);
  });
});
