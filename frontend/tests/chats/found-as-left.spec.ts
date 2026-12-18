/**
 * Chat found as it was left off a phone (F175.3, F160.2), reached by its tab: out of sight it is
 * hidden in the same box, inert, never rebuilt, so that coming back finds the chat open, the list's
 * scroll, its find text and its pages shown, and a new chat's pick and typed text as they were; the
 * picker's modal and the Environments popup close as Chat goes out of sight; and while it is out of
 * sight no chat is in view, so a reply that ends then marks its chat, seen once Chat shows it at its
 * end again. The Projects screen behind Chat is the tab's spec's and the beat's.
 *
 * The worker's backend holds every chat its earlier specs made, everyone's, so a spec names its
 * chats uniquely and finds them by their unique word.
 */

import type { Controller } from '../support/controller';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { text } from '../chat/chat-tab/support';

/** The party's reply in the session's turn: its words, then the turn's end. */
async function reply(controller: Controller, envId: string, session: string, words: string): Promise<void> {
  await controller.play(envId, session, [text(makeUnique('reply'), words)]);
  await controller.finish(envId, session, 'success', words);
}

test.describe('Chat out of sight', () => {
  test('is hidden and never rebuilt: coming back finds the chat open, the list’s scroll, its find text and its pages', async ({
    page,
    people,
    shell,
    chatScreen,
    standaloneChats,
  }) => {
    await people.signIn();
    const token = makeUnique('kept');
    const ids: string[] = [];
    for (let n = 1; n <= 21; n++) ids.push((await standaloneChats.post({ kind: 'pilot', words: `${token} chat ${n}` })).id);
    await chatScreen.open();
    const list = chatScreen.list;
    await list.find.fill(token);
    await expect(list.rows).toHaveCount(20);
    await list.more.click();
    await expect(list.rows).toHaveCount(21);

    // The oldest open, the list scrolled to its foot.
    await list.row(ids[0]!).click();
    await expect(list.selected()).toHaveAttribute('data-chat-id', ids[0]!);
    const pane = list.root.locator('.cl-scroll');
    await pane.evaluate((view) => (view.scrollTop = view.scrollHeight));
    const scrolled = await pane.evaluate((view) => view.scrollTop);
    expect(scrolled).toBeGreaterThan(0);
    await chatScreen.root.evaluate((screen) => (screen.dataset.marked = 'yes'));

    await shell.projectsTab.click();
    await expect(chatScreen.root).toBeHidden();
    await expect(chatScreen.root).toHaveAttribute('inert', '');
    await expect(shell.app).toBeVisible();

    await shell.chatTab.click();
    await expect(page).toHaveURL(new RegExp(`#chat/${ids[0]!}$`));
    await expect(chatScreen.root).toBeVisible();
    await expect(chatScreen.root).toHaveAttribute('data-marked', 'yes');
    await expect(list.find).toHaveValue(token);
    await expect(list.rows).toHaveCount(21);
    await expect(list.selected()).toHaveAttribute('data-chat-id', ids[0]!);
    expect(await pane.evaluate((view) => view.scrollTop)).toBe(scrolled);
  });

  test('keeps a new chat’s pick and typed text; the picker’s modal and the Environments popup close as it goes', async ({ page, people, shell, chatScreen }) => {
    await people.signIn();
    await chatScreen.open();
    await chatScreen.picker.pilot.click();
    await expect(chatScreen.linePilot).toBeVisible();
    await chatScreen.chat.field.fill('Pack the stove.');

    // The modal open as Chat goes out of sight by Back: closed when it comes back.
    await chatScreen.list.newChat.click();
    await expect(chatScreen.modal.root).toBeVisible();
    await page.goBack();
    await expect(chatScreen.root).toBeHidden();
    await shell.chatTab.click();
    await expect(chatScreen.root).toBeVisible();
    await expect(chatScreen.modal.root).toHaveCount(0);
    await expect(page).toHaveURL(/#chat\/new$/);
    await expect(chatScreen.linePilot).toBeVisible();
    await expect(chatScreen.picker.root).toHaveCount(0);
    await chatScreen.chat.expectWords('Pack the stove.');

    // The popup alike.
    await chatScreen.list.envs.click();
    await expect(chatScreen.popup.root).toBeVisible();
    await page.goBack();
    await expect(chatScreen.root).toBeHidden();
    await page.goForward();
    await expect(chatScreen.root).toBeVisible();
    await expect(chatScreen.popup.root).toHaveCount(0);
    await expect(chatScreen.linePilot).toBeVisible();
    await chatScreen.chat.expectWords('Pack the stove.');
  });

  test('has no chat in view: a reply that ends then marks its chat, seen once Chat shows it at its end again', async ({
    people,
    controller,
    chats,
    shell,
    chatScreen,
    standaloneChats,
    deploymentSse,
  }) => {
    await people.signIn();
    const { chat, session } = await standaloneChats.pilot(makeUnique('Which lake?'));
    await reply(controller, chats.store, session, 'The blue one.');
    await chatScreen.open();
    await deploymentSse.ensureConnected();
    const seen = chatScreen.chat.acted('read');
    await chatScreen.list.row(chat.id).click();
    await seen;
    await standaloneChats.send(chat.id, 'And the boat?');
    await chats.working(session);
    await expect(chatScreen.chat.stop).toBeVisible();

    await shell.projectsTab.click();
    await expect(chatScreen.root).toBeHidden();
    await reply(controller, chats.store, session, 'The red one.');
    await expect(shell.chatDot).toBeVisible();
    await expect(chatScreen.list.part(chat.id, 'unread')).toHaveCount(1);
    await expect.poll(async () => (await standaloneChats.get(chat.id)).unread).toBe(true);

    // In sight again, at its end: seen.
    const marked = chatScreen.chat.acted('read');
    await shell.chatTab.click();
    await marked;
    await expect(chatScreen.chat.texts.last()).toHaveText('The red one.');
    await expect(chatScreen.list.part(chat.id, 'unread')).toHaveCount(0);
    await expect(shell.chatDot).toHaveCount(0);
    expect((await standaloneChats.get(chat.id)).unread).toBe(false);
  });
});
