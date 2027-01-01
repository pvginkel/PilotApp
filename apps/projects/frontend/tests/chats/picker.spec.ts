/**
 * New chat's picker and a new chat's page on a phone (F176.12, F179.2), each a view over Chat's list
 * and an entry of its own in the browser's history: Back from each, the arrow, a pick that puts the
 * new chat's view in the picker's place, and a reload, which forgets the pick and keeps the text
 * typed; and the picker as the window leaves a phone's width, where it is the page's modal. What the
 * picker shows, its lists, its keys, its two forms and how each closes, is the unit suite's
 * (src/components/environments/env-picker-list.browser.test.tsx, env-picker-keys.browser.test.tsx and
 * src/components/chats/chat-screen-picker.browser.test.tsx), and its rows following the fleet
 * popup.spec.ts's and popup-rename.spec.ts's.
 */

import { test, expect } from '../support/fixtures';

const PHONE = { width: 390, height: 844 };

test.describe("A new chat's page on a phone", () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test("a reload forgets a new chat's pick and keeps its typed text: the picker on its page, the composer disabled whole; its arrow is back to Chat's list, and Back from there the home", { tag: '@persist' }, async ({
    people,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    await chatScreen.open();
    await chatScreen.list.newChat.click();
    await chatScreen.modal.pilot.click();
    await expect(chatScreen.linePilot).toBeVisible();
    await expect(chatScreen.picker.root).toHaveCount(0);
    await chatScreen.chat.field.pressSequentially('Where do we camp?');

    await page.reload();
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(chatScreen.line).toBeEmpty();
    await expect(chatScreen.picker.root).toBeVisible();
    // Nowhere to send to, the text kept in the field it cannot be sent from.
    await expect(chatScreen.chat.box).toHaveClass(/\boff\b/);
    await chatScreen.chat.expectWords('Where do we camp?');

    await chatScreen.back.click();
    await expect(page).toHaveURL('/projects/chat');
    await expect(chatScreen.list.root).toBeVisible();
    await expect(chatScreen.conversation).toHaveCount(0);
    // Esc is the same way back.
    await page.goForward();
    await expect(chatScreen.title).toHaveText('New chat');
    await page.keyboard.press('Escape');
    await expect(page).toHaveURL('/projects/chat');
    await expect(chatScreen.conversation).toHaveCount(0);
    await page.goBack();
    await expect(page.getByTestId('home')).toBeVisible();
    await expect(chatScreen.root).toBeHidden();
  });

  test("New chat in the list's head opens the picker as a view of its own, which Back takes off; a pick opens the new chat's view over the list", { tag: ['@core', '@flow'] }, async ({
    people,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    await chatScreen.open();
    const modal = chatScreen.modal;

    await chatScreen.list.newChat.click();
    await expect(modal.root).toBeVisible();
    await page.goBack();
    await expect(modal.root).toHaveCount(0);
    await expect(chatScreen.list.root).toBeVisible();

    // A pick: the view closed, the new chat's view in its place.
    await chatScreen.list.newChat.click();
    await modal.pilot.click();
    await expect(modal.root).toHaveCount(0);
    await expect(chatScreen.picker.root).toHaveCount(0);
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(page).toHaveURL('/projects/chat/new');

    // Back from the new chat is the list, and from the list the home.
    await page.goBack();
    await expect(chatScreen.list.root).toBeVisible();
    await page.goBack();
    await expect(page.getByTestId('home')).toBeVisible();
  });

  test("New chat's view closes as the window leaves a phone's width", { tag: '@flow' }, async ({ people, chatScreen, page }) => {
    await people.signIn();
    await chatScreen.open();

    await chatScreen.list.newChat.click();
    await expect(chatScreen.modal.root).toBeVisible();
    await page.setViewportSize({ width: 1280, height: 720 });
    await expect(chatScreen.modal.root).toHaveCount(0);
    // Its view's entry taken off, `/projects/chat` off a phone a new chat, beside the list.
    await expect(page).toHaveURL('/projects/chat/new');
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(chatScreen.title).toBeVisible();
    await expect(chatScreen.list.root).toBeVisible();

    // Off a phone it is the page's modal, which New chat pressed again closes, and Chat going out of sight, no press in the page.
    await chatScreen.list.newChat.click();
    await expect(chatScreen.modal.root).toBeVisible();
    await expect(chatScreen.list.newChat).toHaveAttribute('aria-expanded', 'true');
    await chatScreen.list.newChat.click();
    await expect(chatScreen.modal.root).toHaveCount(0);
    await chatScreen.list.newChat.click();
    await expect(chatScreen.modal.root).toBeVisible();
    await page.goBack();
    await expect(chatScreen.root).toBeHidden();
    await page.goForward();
    await expect(chatScreen.root).toBeVisible();
    await expect(chatScreen.picker.root).toBeVisible();
    await expect(chatScreen.modal.root).toHaveCount(0);
  });
});
