/**
 * What crosses between the shell and a frame, with the real shell and the tests' tiny app: the person goes on while
 * an app's page still loads, or while a word of it is on its way. However it goes, the address bar, the frame that
 * shows and the app in it agree at the end, and the next move goes on from there.
 */

import { expect, test } from '../support/fixtures';
import type { FramesPage } from '../support/page-objects/frames-page';

/** The app is at `href` as the shell has it, and stays in step: its next move and the way back from that lead right. */
async function endsAt(apps: FramesPage, app: 'harbour' | 'lighthouse', href: string): Promise<void> {
  await apps.areAt(app, href);
  await apps[app].link('Ship 8').click();
  await apps.areAt(app, `/${app}/ships/8`);
  await apps[app].button('Back').click();
  await apps.areAt(app, href);
}

test.describe('While an app’s page still loads,', () => {
  test('a press on another entry of the app leads there', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
    await apps.answers('harbour', 'late');
    await people.signIn();
    await shell.open('/harbour/ships/7');
    await apps.entry('Charts').click();
    await expect(page).toHaveURL('/harbour/charts');

    await apps.answers('harbour', 'well');
    await endsAt(apps, 'harbour', '/harbour/charts');
    await expect(apps.harbour.element).toHaveAttribute('src', '/ui/harbour/ships/7');
  });

  test('Back leads back', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
    await apps.answers('harbour', 'late');
    await people.signIn();
    await shell.open('/harbour/ships/7#log/{a}');
    await apps.entry('Charts').click();
    await expect(page).toHaveURL('/harbour/charts');
    await page.goBack();

    await apps.answers('harbour', 'well');
    await expect(apps.harbour.came).toHaveText('returned at 0, loaded at 0');
    await endsAt(apps, 'harbour', '/harbour/ships/7#log/{a}');
  });

  test('Back to another app leaves it out of view, and forward shows it where it was to be', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
    await apps.answers('lighthouse', 'late');
    await people.signIn();
    await shell.open('/harbour/ships');
    await apps.harbour.link('Elsewhere').click();
    await expect(page).toHaveURL(/\/lighthouse\/lamp/);
    await page.goBack();
    await apps.areAt('harbour', '/harbour/ships');

    await apps.answers('lighthouse', 'well');
    await expect(apps.lighthouse.shown).toHaveText('hidden');
    await apps.areAt('harbour', '/harbour/ships');
    await page.goForward();
    await endsAt(apps, 'lighthouse', '/lighthouse/lamp?by=night#log/{a}');
  });

  test('going to another app and back to another place in this one leads there', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
    await apps.answers('harbour', 'late');
    await people.signIn();
    await shell.open('/harbour');
    await apps.entry('Lighthouse').click();
    await apps.areAt('lighthouse', '/lighthouse');
    await apps.lighthouse.link('Elsewhere').click();
    await expect(page).toHaveURL('/harbour/ships/9');

    await apps.answers('harbour', 'well');
    await endsAt(apps, 'harbour', '/harbour/ships/9');
    await expect(apps.lighthouse.address).toHaveText('/lighthouse');
  });
});

test.describe('While a move in the frame is on its way,', () => {
  test('Back wins, and the move is undone', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
    await people.signIn();
    await shell.open('/harbour');
    await apps.harbour.button('Open the log').click();
    await apps.areAt('harbour', '/harbour/log');
    await apps.crossed('harbour', 'Ship 8', 'back');

    await expect(apps.harbour.came).toHaveText('returned at 0, loaded at 0');
    await endsAt(apps, 'harbour', '/harbour');
    // The entry that Back led away from is there still, but for the last move, which took its place.
    await page.goForward();
    await apps.areAt('harbour', '/harbour/ships/8');
  });

  test('a press on another app wins, and the move is undone out of view', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
    await people.signIn();
    await shell.open('/harbour/ships/7');
    await apps.areAt('harbour', '/harbour/ships/7');
    const entries = await page.evaluate(() => history.length);
    // It has no frame to ask first, so the shell goes there at once.
    await apps.crossed('harbour', 'Open the log', { entry: 'Lighthouse' });

    await apps.areAt('lighthouse', '/lighthouse');
    await expect(apps.harbour.address).toHaveText('/harbour/log');
    expect(await page.evaluate(() => history.length)).toBe(entries + 1);
    await page.goBack();
    await endsAt(apps, 'harbour', '/harbour/ships/7');
  });

  test('a press on another entry of the app comes after it', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
    await people.signIn();
    await shell.open('/harbour');
    await apps.areAt('harbour', '/harbour');
    await apps.crossed('harbour', 'Ship 8', { entry: 'Charts' });

    await apps.areAt('harbour', '/harbour/charts');
    await expect(apps.harbour.came).toHaveText('moved at 2, loaded at 0');
    await page.goBack();
    await endsAt(apps, 'harbour', '/harbour/ships/8');
  });
});

test('two presses at once lead to the last alone', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  await apps.areAt('harbour', '/harbour');
  await page.evaluate(() => {
    for (const title of ['Ships', 'Charts']) document.querySelector<HTMLElement>(`[data-testid="shell.entries"] a[title="${title}"]`)!.click();
  });

  await apps.areAt('harbour', '/harbour/charts');
  await expect(apps.harbour.came).toHaveText('moved at 1, loaded at 0');
  await endsAt(apps, 'harbour', '/harbour/charts');
});
