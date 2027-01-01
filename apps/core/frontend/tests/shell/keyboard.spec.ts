/**
 * A phone's keyboard over the shell and the app in its frame (F175.5): the page shrinks for it, and the shell, which alone
 * can tell, takes the navigation away and tells the apps. Headless there is no keyboard, so the spec shrinks the page after
 * the tap, as one does. What counts as one is src/lib/keyboard.browser.test.tsx's.
 */

import { expect, test } from '../support/fixtures';

const PHONE = { width: 390, height: 844 };
const KEYBOARD = 320;

test('while it is up for a field of the app’s the navigation is gone, the app has its room and hears of it, a hidden one too', { tag: ['@core', '@platform'] }, async ({ page, people, shell, apps }) => {
  const { harbour, lighthouse } = apps;
  await page.setViewportSize(PHONE);
  await people.signIn();
  await shell.open('/lighthouse');
  await expect(lighthouse.name).toBeVisible();
  await apps.tab('Ships').click();
  await expect(harbour.keyboard).toHaveText('no keyboard');

  await harbour.words.click();
  await expect(apps.tabs).toBeVisible();
  await page.setViewportSize({ ...PHONE, height: PHONE.height - KEYBOARD });
  await expect(apps.tabs).toHaveCount(0);
  await expect(harbour.keyboard).toHaveText('the keyboard is up');
  await expect(lighthouse.keyboard).toHaveText('the keyboard is up');
  const frame = (await harbour.element.boundingBox())!;
  expect(frame.y + frame.height).toBeCloseTo(PHONE.height - KEYBOARD, 0);

  // A tap that takes the focus off the field lands before the keyboard goes.
  await harbour.button('Keep the tab').click();
  await expect(harbour.note).toContainText('"tab":"log"');
  await expect(apps.tabs).toHaveCount(0);
  await expect(harbour.keyboard).toHaveText('the keyboard is up');
  await page.setViewportSize(PHONE);
  await expect(apps.tabs).toBeVisible();
  await expect(harbour.keyboard).toHaveText('no keyboard');
  await expect(lighthouse.keyboard).toHaveText('no keyboard');
});

test('an app whose page comes while it is up hears so from its start', { tag: '@platform' }, async ({ page, people, shell, apps }) => {
  await page.setViewportSize(PHONE);
  await people.signIn();
  await shell.open('/harbour');
  await apps.harbour.words.click();
  await page.setViewportSize({ ...PHONE, height: PHONE.height - KEYBOARD });
  await expect(apps.harbour.keyboard).toHaveText('the keyboard is up');
  await apps.harbour.link('Elsewhere').click();
  await apps.areAt('lighthouse', '/lighthouse/lamp?by=night#log/{a}');
  await expect(apps.lighthouse.keyboard).toHaveText('the keyboard is up');
  await expect(apps.tabs).toHaveCount(0);
});
