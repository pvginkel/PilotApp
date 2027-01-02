/**
 * The keys, the focus and the presses over the shell and the apps in its frames, with the real shell and the tests' tiny
 * app (F110, F148): a key acts in the app that shows, whatever the person pressed last, and in none that doesn't; Esc
 * and `?` reach the shell from a frame, behind the app; whoever came to the bar by the keyboard stays there; a press that
 * closes something of the shell's does nothing in the app, and one on the bar closes what an app has open and does its own
 * work too; and one press that writes is under way at a time in all the pages. Each piece's own cases are the unit tests
 * beside it: src/lib/keys, src/lib/presses, src/hooks/use-focus-place and src/components/shell/clear-layer.
 */

import type { Page } from '@playwright/test';
import { expect, test } from '../support/fixtures';
import { expectConsoleError } from '../support/helpers';
import type { FramesPage } from '../support/page-objects/frames-page';

/** The harbour's frame has the focus, which nothing here gives it: the shell does, a moment after it has done with it. */
const harbourHasTheFocus = (page: Page) =>
  expect.poll(() => page.evaluate(() => document.activeElement?.getAttribute('data-testid'))).toBe('shell.frame.harbour');

/** The shell has given the focus where it was to, by a timer that ran before this one. */
const focusIsGiven = (page: Page) => page.evaluate(() => new Promise((done) => setTimeout(done)));

/** The next Esc closes what is open in the app, its cargo's list unless it is something else. */
async function actsInTheHarbour(page: Page, { harbour }: FramesPage, open = harbour.cargo): Promise<void> {
  await harbourHasTheFocus(page);
  await expect(open).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(open).toHaveCount(0);
}

test('the app that shows has the keys at once, after a press on an entry, a link and Back', { tag: ['@core', '@flow'] }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  await expect(apps.harbour.name).toBeVisible();
  const { harbour, lighthouse } = apps;
  const cargo = harbour.button('Cargo');

  await cargo.click();
  await apps.entry('Lighthouse').click();
  await expect(lighthouse.name).toBeVisible();
  await page.keyboard.press('Escape');
  await apps.entry('Harbour').click();
  await actsInTheHarbour(page, apps);

  await cargo.click();
  await apps.entry('Lighthouse').click();
  await expect(lighthouse.name).toBeVisible();
  await page.goBack();
  await actsInTheHarbour(page, apps);

  await cargo.click();
  await apps.entry('Lighthouse').click();
  await lighthouse.link('Elsewhere').click();
  await apps.areAt('harbour', '/harbour/ships/9');
  await actsInTheHarbour(page, apps);

  // The entry that shows already, by which nothing moves.
  await cargo.click();
  await apps.entry('Ships').click();
  await actsInTheHarbour(page, apps);
});

test('the app has the keys again once a menu, the list of keys or a toast of the shell’s is done with', { tag: '@flow' }, async ({ page, people, shell, apps, toastHelper }) => {
  await people.signIn();
  await shell.open('/harbour');
  await apps.harbour.button('Cargo').click();
  await shell.user.click();
  await expect(shell.theme).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(shell.theme).toHaveCount(0);
  await actsInTheHarbour(page, apps);

  await apps.harbour.button('Cargo').click();
  await page.keyboard.press('?');
  await expect(shell.keys).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(shell.keys).toHaveCount(0);
  await actsInTheHarbour(page, apps);

  await apps.harbour.button('Copy').click();
  await apps.harbour.button('Manifest').click();
  await toastHelper.dismissToast();
  await toastHelper.expectNoToast();
  await actsInTheHarbour(page, apps, apps.harbour.manifest);

  await apps.harbour.button('Cargo').click();
  await apps.harbour.button('Copy').click();
  await (await toastHelper.waitForToast()).getByRole('button', { name: 'Close' }).press('Enter');
  await toastHelper.expectNoToast();
  await actsInTheHarbour(page, apps);
});

test('whoever came to the bar by the keyboard is at the part that they opened something from as it closes, and the app has the keys where a press opened it', { tag: ['@core', '@flow'] }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  await apps.harbour.button('Cargo').click();
  await focusIsGiven(page);
  await shell.user.focus();
  await page.keyboard.press('Shift+Tab');
  for (const [opener, opened] of [
    [shell.usage, shell.usagePopover],
    [shell.user, shell.theme],
  ]) {
    await expect(opener).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(opened).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(opened).toHaveCount(0);
    await focusIsGiven(page);
    await expect(opener).toBeFocused();
    await page.keyboard.press('Tab');
  }
  await harbourHasTheFocus(page);

  for (const [opener, opened] of [
    [shell.usage, shell.usagePopover],
    [shell.user, shell.theme],
  ]) {
    await expect(apps.harbour.cargo).toBeVisible();
    await opener.click();
    await expect(opened).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(opened).toHaveCount(0);
    await actsInTheHarbour(page, apps);
    await apps.harbour.button('Cargo').click();
  }
});

test('the next app has the keys as its entry is opened with Enter by whoever closed the usage ring with Esc', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  await apps.harbour.button('Cargo').click();
  await apps.entry('Lighthouse').click();
  await expect(apps.lighthouse.name).toBeVisible();
  await focusIsGiven(page);

  await shell.usage.focus();
  await page.keyboard.press('Enter');
  await expect(shell.usagePopover).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(shell.usagePopover).toHaveCount(0);
  await focusIsGiven(page);
  await expect(shell.usage).toBeFocused();

  await apps.entry('Harbour').press('Enter');
  await actsInTheHarbour(page, apps);
});

test('while the shell shows a page of its own, no key acts in the hidden frame', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbours');
  await apps.entry('Harbour').click();
  await expect(apps.harbour.name).toBeVisible();
  await apps.harbour.button('Cargo').click();
  await page.goBack();
  await expect(apps.screen.getByText('Not Found')).toBeVisible();

  await expect(apps.screen).toBeFocused();
  await page.keyboard.press('Escape');
  await page.keyboard.press('?');
  await expect(shell.keys).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(shell.keys).toHaveCount(0);

  await page.goForward();
  await actsInTheHarbour(page, apps);
});

test.describe('A field that has the focus from the start', () => {
  test('keeps it as its app comes in sight', { tag: '@platform' }, async ({ page, people, shell, apps }) => {
    await people.signIn();
    await shell.open('/harbour/write');
    await expect(apps.harbour.name).toBeVisible();
    await expect(apps.harbour.words).toBeFocused();
    await page.keyboard.type('Rain');
    await expect(apps.harbour.words).toHaveValue('Rain');
  });

  test('takes it from nobody where its app opens out of view', { tag: '@platform' }, async ({ page, people, shell, apps }) => {
    await apps.answers('lighthouse', 'late');
    await people.signIn();
    await shell.open('/lighthouse/write');
    await apps.entry('Harbour').click();
    await expect(apps.harbour.name).toBeVisible();
    await apps.harbour.words.click();
    await page.keyboard.type('Rain');

    await apps.answers('lighthouse', 'well');
    await expect(apps.lighthouse.shown).toHaveText('hidden');
    await expect(apps.lighthouse.element).toHaveCSS('display', 'none');
    await page.keyboard.type(' and wind');
    await expect(apps.harbour.words).toHaveValue('Rain and wind');

    await apps.entry('Lighthouse').click();
    await expect(apps.lighthouse.name).toBeVisible();
    await apps.lighthouse.words.click();
    await page.keyboard.type('Fog');
    await expect(apps.lighthouse.words).toHaveValue('Fog');
  });
});

test('Esc closes the app’s things before the shell’s, and neither it nor ? acts in the shell from a text field', { tag: ['@core', '@flow'] }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  await apps.harbour.button('Cargo').click();
  await shell.user.click();
  await expect(shell.theme).toBeVisible();
  // By the keyboard into the frame, past the menu that stays open.
  await expect(shell.profile).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(shell.signOut).toBeFocused();
  await page.keyboard.press('Tab');
  await harbourHasTheFocus(page);
  await apps.harbour.words.focus();
  await page.keyboard.press('Escape');
  await page.keyboard.press('?');
  await expect(apps.harbour.words).toHaveValue('?');
  await expect(apps.harbour.cargo).toBeVisible();
  await expect(shell.theme).toBeVisible();

  await apps.harbour.button('Cargo').focus();
  await page.keyboard.press('Escape');
  await expect(apps.harbour.cargo).toHaveCount(0);
  await expect(shell.theme).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(shell.theme).toHaveCount(0);
  await expect(shell.keys).toHaveCount(0);
});

test('? opens the list of keys over the app and all, also from a page that was loaded again in the frame', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  await expect(apps.harbour.name).toBeVisible();
  await apps.harbour.inside.locator(':root').evaluate(() => {
    document.documentElement.dataset.old = 'yes';
    location.reload();
  });
  await expect(apps.harbour.inside.locator(':root')).not.toHaveAttribute('data-old');
  await expect(apps.harbour.name).toBeVisible();
  await harbourHasTheFocus(page);

  // Over the app's modal dialog too, which is there again once the list is closed.
  await apps.harbour.button('Cast off').click();
  await expect(apps.harbour.dialog).toBeVisible();
  await page.keyboard.press('?');
  await expect(shell.keys).toBeVisible();
  const { x, y, width, height } = (await shell.keys.boundingBox())!;
  const { width: windowWidth, height: windowHeight } = page.viewportSize()!;
  expect([x + width / 2, y + height / 2].map(Math.round)).toEqual([windowWidth / 2, windowHeight / 2]);
  expect(await page.evaluate(([x, y]) => document.elementFromPoint(x, y)!.closest('[data-testid]')!.getAttribute('data-testid'), [x + 10, y + 10])).toBe('shell.keys');
  await page.keyboard.press('?');
  await expect(shell.keys).toHaveCount(0);
  await harbourHasTheFocus(page);
  await expect(apps.harbour.dialog).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(apps.harbour.dialog).toHaveCount(0);
});

test('while a menu of the shell’s is open, a press over the app closes it and does nothing else, and the next is the app’s', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  await apps.harbour.button('Cargo').click();
  await shell.user.click();
  await expect(shell.theme).toBeVisible();
  const { x, y, width, height } = (await apps.harbour.button('Open the log').boundingBox())!;
  const press = () => page.mouse.click(x + width / 2, y + height / 2);
  await press();
  await expect(shell.theme).toHaveCount(0);
  await expect(apps.clearLayer).toHaveCount(0);
  await expect(apps.harbour.cargo).toBeVisible();
  await expect(page).toHaveURL('/harbour');

  await press();
  await apps.areAt('harbour', '/harbour/log');
});

test('a press on the bar closes the app’s popover and does its own work there, and what Esc alone closes stays', { tag: '@flow' }, async ({ people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  await apps.harbour.button('Cargo').click();
  await apps.harbour.button('Manifest').click();
  await expect(apps.harbour.manifest).toBeVisible();
  await shell.user.click();
  await expect(apps.harbour.manifest).toHaveCount(0);
  await expect(apps.harbour.cargo).toBeVisible();
  await expect(shell.theme).toBeVisible();
});

test('one press that writes is under way at a time over all the apps, for as long as its page is there, and a write of no press holds none', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  const { harbour, lighthouse } = apps;
  await harbour.button('Let the crane lift one').click();
  await expect(harbour.crates).toHaveText('Crates: 1');
  await apps.entry('Lighthouse').click();
  await lighthouse.button('Lift a crate').click();
  await expect(lighthouse.crates).toHaveText('Crates: 1');

  // The press before the write of no press would have made it the third.
  await apps.entry('Harbour').click();
  await harbour.button('Lift a crate').click();
  await harbour.button('Let the crane lift one').click();
  await expect(harbour.crates).toHaveText('Crates: 2');

  // The word that the lighthouse's is over comes to the harbour a moment later.
  await lighthouse.press('Set it down');
  await expect(async () => {
    await harbour.button('Lift a crate').click();
    await expect(harbour.crates).toHaveText('Crates: 3', { timeout: 100 });
  }).toPass();

  // The harbour's goes with its page, which nobody can set down any more.
  await harbour.inside.locator(':root').evaluate(() => location.reload());
  await expect(harbour.crates).toHaveText('Crates: 0');
  await apps.entry('Lighthouse').click();
  await lighthouse.button('Lift a crate').click();
  await expect(lighthouse.crates).toHaveText('Crates: 2');
  await lighthouse.press('Set it down');

  // So it does as soon as that page is gone, whatever comes after it.
  await apps.entry('Harbour').click();
  await expect(async () => {
    await harbour.button('Lift a crate').click();
    await expect(harbour.crates).toHaveText('Crates: 1', { timeout: 100 });
  }).toPass();
  await expectConsoleError(page, /502/);
  await apps.answers('harbour', 'not');
  await harbour.inside.locator(':root').evaluate(() => location.reload());
  await expect(harbour.inside.getByText('502 Bad Gateway')).toBeAttached();
  await apps.entry('Lighthouse').click();
  await lighthouse.button('Lift a crate').click();
  await expect(lighthouse.crates).toHaveText('Crates: 3');
});
