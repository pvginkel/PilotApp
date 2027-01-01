/**
 * A press on an entry of the navigation, with the real shell and the tests' tiny app: it leads to where the person was
 * in the entry, or where the app says. What the navigation looks like is src/components/shell/entries.browser.test.tsx's,
 * and what is made of each thing that an app can say src/hooks/use-entry-press.browser.test.ts's.
 */

import { expect, test } from '../support/fixtures';

const PHONE = { width: 390, height: 844 };

test('leads to where the person was in it, after a reload too, as an entry over the last and with no note', { tag: '@persist' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour?wind=W#log/{a}');
  await apps.harbour.button('Keep the tab').click();
  await expect(apps.harbour.note).toHaveText('{"tab":"log"}');
  await apps.entry('Ships').click();
  await apps.areAt('harbour', '/harbour/ships');
  await apps.harbour.link('Ship 8').click();
  await apps.areAt('harbour', '/harbour/ships/8');
  await apps.entry('Lighthouse').click();
  await apps.areAt('lighthouse', '/lighthouse');

  await page.reload();
  await apps.areAt('lighthouse', '/lighthouse');
  const before = await page.evaluate(() => history.length);
  await apps.entry('Ships').click();
  await apps.areAt('harbour', '/harbour/ships/8');
  await apps.entry('Harbour').click();
  await apps.areAt('harbour', '/harbour?wind=W#log/{a}');
  await expect(apps.harbour.note).toHaveText('{}');
  await expect(apps.harbour.came).toHaveText(/^moved at/);
  expect(await page.evaluate(() => history.length)).toBe(before + 2);

  // The entry that the page is in.
  await apps.entry('Harbour').click();
  await page.goBack();
  await apps.areAt('harbour', '/harbour/ships/8');
});

test('with a key held or the middle button it is the browser’s own, on the address where the person was', { tag: '@flow' }, async ({ context, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  await apps.harbour.link('Ship 8').click();
  await apps.areAt('harbour', '/harbour/ships/8');
  await apps.entry('Lighthouse').click();
  await apps.areAt('lighthouse', '/lighthouse');
  for (const how of ['the middle button', 'a key held']) {
    const opened = context.waitForEvent('page');
    await apps.entry('Ships').click(how === 'a key held' ? { modifiers: ['ControlOrMeta'] } : { button: 'middle' });
    const tab = await opened;
    await expect(tab).toHaveURL('/harbour/ships/8');
    await tab.close();
  }
  await apps.areAt('lighthouse', '/lighthouse');
});

test('after an old address, which its app writes anew as another entry’s, each entry leads to where the person was in it, with a key held too', { tag: '@flow' }, async ({ page, context, people, shell, apps }) => {
  const opensAt = async (entry: string, href: string) => {
    const opened = context.waitForEvent('page');
    await apps.entry(entry).click({ modifiers: ['ControlOrMeta'] });
    const tab = await opened;
    await expect(tab).toHaveURL(href);
    await tab.close();
  };
  await people.signIn();
  await shell.open('/harbour#chart/north');
  await apps.areAt('harbour', '/harbour/charts/north');
  await opensAt('Harbour', '/harbour');

  // Typed into the open page.
  await apps.entry('Ships').click();
  await apps.harbour.link('Ship 8').click();
  await apps.areAt('harbour', '/harbour/ships/8');
  await page.evaluate(() => void (location.hash = '#chart/south'));
  await apps.areAt('harbour', '/harbour/charts/south');
  await opensAt('Charts', '/harbour/charts/south');
  await opensAt('Ships', '/harbour/ships/8');
  await apps.entry('Ships').click();
  await apps.areAt('harbour', '/harbour/ships/8');
});

test('on a phone it goes the app’s own way: to the list over the home, and Back to the home', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await page.setViewportSize(PHONE);
  await people.signIn();
  await shell.open('/harbour?wind=W');
  await apps.areAt('harbour', '/harbour?wind=W');
  await apps.tab('Ships').click();
  await apps.areAt('harbour', '/harbour/ships');
  await expect(apps.harbour.note).toHaveText('{"overHome":true}');
  await expect(apps.harbour.came).toHaveText('moved at 1, loaded at 0');
  await apps.tab('Harbour').click();
  await apps.areAt('harbour', '/harbour?wind=W');
  await expect(apps.harbour.came).toHaveText('returned at 0, loaded at 0');

  // The list again, from a ship over it, and the home in the place of one that lies on none.
  await apps.tab('Ships').click();
  await apps.harbour.link('Ship 8').click();
  await expect(apps.harbour.note).toHaveText('{"overList":true,"over":1}');
  await apps.tab('Harbour').click();
  await apps.areAt('harbour', '/harbour');
  await expect(apps.harbour.came).toHaveText('moved at 2, loaded at 0');

  // From another app there is no way back, and nothing of that app's to take the place of.
  await apps.tab('Lighthouse').click();
  await apps.areAt('lighthouse', '/lighthouse');
  await apps.tab('Harbour').click();
  await apps.areAt('harbour', '/harbour');
  await expect(apps.harbour.came).toHaveText('moved at 4, loaded at 0');
  await page.goBack();
  await apps.areAt('lighthouse', '/lighthouse');
});

test('an app whose page says nothing in a moment holds no press back', { tag: '@flow' }, async ({ page, people, shell, apps }) => {
  await people.signIn();
  await shell.open('/harbour');
  await apps.entry('Lighthouse').click();
  await apps.areAt('lighthouse', '/lighthouse');
  // Its page is gone, and another there, which knows nothing of the shell.
  await apps.harbour.inside.locator(':root').evaluate(() => window.location.assign('/logo.png'));
  await expect(apps.harbour.inside.locator('img')).toBeAttached();

  await apps.entry('Ships').click();
  await expect(page).toHaveURL('/harbour/ships');
  await expect(apps.entry('Ships')).toHaveAttribute('aria-current', 'page');
});
