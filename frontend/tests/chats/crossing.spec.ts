/**
 * A window that crosses a phone's width (F175.6; 078's close-out B12), against chats made through
 * Chat's own routes: Chat's layout goes with it and the screen stays as it was left. A new chat's
 * pick, its model and effort and its typed text, the chat open and the list's find text are kept
 * both ways; off a phone `#chat/` opens the chat last open. The pickers and the popup, which close as
 * the window crosses, are src/components/chats/chat-screen-crossing.browser.test.tsx's,
 * chat-screen-picker.browser.test.tsx's and chat-screen-popup.browser.test.tsx's beside it.
 *
 * The worker's backend holds every chat its earlier specs made, and its fleet their environments, so
 * a spec names its environments and their repositories uniquely.
 */

import type { Page } from '@playwright/test';
import type { Controller } from '../support/controller';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { text } from '../chat/chat-tab/support';

const PHONE = { width: 390, height: 844 };
const DESK = { width: 1280, height: 720 };

/** The hash of the page's address. */
const hashOf = (page: Page) => page.evaluate(() => window.location.hash);

/** The party's reply in the session's turn: its words, then the turn's end. */
async function reply(controller: Controller, envId: string, session: string, words: string): Promise<void> {
  await controller.play(envId, session, [text(makeUnique('reply'), words)]);
  await controller.finish(envId, session, 'success', words);
}

test.describe("A window that crosses a phone's width", () => {
  test("keeps a new chat's pick, its model and effort and its typed text, both ways", { tag: '@flow' }, async ({ people, chatScreen, page }) => {
    await people.signIn();
    await chatScreen.open();
    const view = chatScreen.chat;
    await chatScreen.picker.pilot.click();
    await expect(chatScreen.linePilot).toHaveText('Pilot');
    await view.menuButton.click();
    await view.models.and(page.locator('[data-value="sonnet"]')).click();
    await page.keyboard.press('Escape');
    await expect(view.menu).toHaveCount(0);
    await expect(view.runsOn).toHaveText('Sonnet · Extra');
    await view.field.pressSequentially('Where do we camp?');

    // Onto a phone: the new chat's view, as it was.
    await page.setViewportSize(PHONE);
    await expect(chatScreen.back).toBeVisible();
    expect(await hashOf(page)).toBe('#chat/new');
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(chatScreen.linePilot).toHaveText('Pilot');
    await expect(view.runsOn).toHaveText('Sonnet · Extra');
    await view.expectWords('Where do we camp?');
    await expect(view.box).not.toHaveClass(/\boff\b/);

    // Off it again: the new chat beside the list, as it was.
    await page.setViewportSize(DESK);
    await expect(chatScreen.list.divider).toBeVisible();
    await expect(chatScreen.back).toHaveCount(0);
    expect(await hashOf(page)).toBe('#chat/new');
    await expect(chatScreen.linePilot).toHaveText('Pilot');
    await expect(view.runsOn).toHaveText('Sonnet · Extra');
    await view.expectWords('Where do we camp?');
    await expect(view.box).not.toHaveClass(/\boff\b/);
  });

  test("keeps the chat open and the list's find text; off a phone `#chat/` opens the chat last open", { tag: '@flow' }, async ({ people, controller, chats, chatScreen, standaloneChats, page }) => {
    await people.signIn();
    const { chat, session } = await standaloneChats.pilot(makeUnique('Which trail?'));
    await reply(controller, chats.store, session, 'The north one.');
    await chatScreen.open();
    const list = chatScreen.list;
    await list.find.fill(chat.title);
    await expect.poll(() => list.ids()).toEqual([chat.id]);
    await list.row(chat.id).click();
    await expect(chatScreen.title).toHaveText(chat.title);
    await expect(list.selected()).toHaveAttribute('data-chat-id', chat.id);

    // Onto a phone: the chat's view, its head marked.
    await page.setViewportSize(PHONE);
    await expect(chatScreen.back).toBeVisible();
    expect(await hashOf(page)).toBe(`#chat/${chat.id}`);
    await expect(chatScreen.title).toHaveText(chat.title);
    await expect(chatScreen.mark).toBeVisible();
    await expect(chatScreen.chat.replies.last()).toContainText('The north one.');

    // Its arrow to the list, the find text as it was left.
    await chatScreen.back.click();
    await expect(list.root).toBeVisible();
    expect(await hashOf(page)).toBe('#chat/');
    await expect(list.find).toHaveValue(chat.title);
    expect(await list.ids()).toEqual([chat.id]);

    // Off a phone `#chat/` is the chat last open, its row selected, the head with no mark.
    await page.setViewportSize(DESK);
    await expect.poll(() => hashOf(page)).toBe(`#chat/${chat.id}`);
    await expect(chatScreen.title).toHaveText(chat.title);
    await expect(list.selected()).toHaveAttribute('data-chat-id', chat.id);
    await expect(list.find).toHaveValue(chat.title);
    await expect(chatScreen.mark).toHaveCount(0);
  });
});
