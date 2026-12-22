/**
 * On a phone the bottom tabs give way to the keyboard (P-378 §7): while a text field has the focus
 * and the window has dropped by a keyboard's height, the tab line, a project's and the home's, is
 * gone and the page takes its room; it comes back as the keyboard goes, the window growing back,
 * and not before, though the field lose the focus. A drop with no text field focused, or one
 * shorter than a keyboard, leaves it.
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

const PHONE = { width: 390, height: 844 };
/** What a keyboard takes off the window. */
const KEYBOARD = 320;
/** A drop no keyboard makes: the browser's own bar, say. */
const SHORT = 100;

const dropBy = (page: Page, by: number) => page.setViewportSize({ width: PHONE.width, height: PHONE.height - by });

/** The keyboard up over `field` and gone again: the tabs away and the page to the window's foot, then back. */
async function expectTabsGiveWay(page: Page, tabs: Locator, field: Locator, above: Locator): Promise<void> {
  await field.focus();
  await expect(tabs).toBeVisible();

  await dropBy(page, KEYBOARD);
  await expect(tabs).toHaveCount(0);
  await expect(field).toBeFocused();
  await expect.poll(async () => {
    const box = (await above.boundingBox())!;
    return box.y + box.height;
  }).toBeCloseTo(PHONE.height - KEYBOARD, 0);
  // The focus off the field, the keyboard not yet gone: the page stands as it was.
  await field.blur();
  await expect(tabs).toHaveCount(0);

  await dropBy(page, 0);
  await expect(tabs).toBeVisible();

  // A drop shorter than a keyboard leaves them, and so does a keyboard's with no text field focused.
  await field.focus();
  await dropBy(page, SHORT);
  await expect(tabs).toBeVisible();
  await dropBy(page, 0);
  await field.blur();
  await dropBy(page, KEYBOARD);
  await expect(tabs).toBeVisible();
  await field.focus();
  await expect(tabs).toHaveCount(0);
}

test.describe('On a phone, the keyboard', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('takes a project’s tabs away while its composer has the focus, the page taking their room, and gives them back as it goes', async ({
    page,
    people,
    projects,
    timeline,
    phoneTabs,
    chat,
  }) => {
    const me = await people.signIn();
    await timeline.open(await projects.makeWithSession({ name: makeUnique('Keys'), members: [me.handle!] }));
    await phoneTabs.tab('chat').click();
    await expect(chat.field).toBeVisible();

    await expectTabsGiveWay(page, phoneTabs.root, chat.field, phoneTabs.page);
  });

  test('takes the home’s tabs away while Chat’s find field has the focus, and gives them back as it goes', async ({
    page,
    people,
    chatScreen,
    shell,
  }) => {
    await people.signIn();
    await chatScreen.open();
    await expect(chatScreen.list.find).toBeVisible();

    await expectTabsGiveWay(page, shell.homeTabs, chatScreen.list.find, chatScreen.list.root);
  });
});
