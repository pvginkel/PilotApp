/**
 * Chat found as it was left off a phone (F175.3, F160.2), reached by its tab: out of sight it is
 * hidden in the same box, inert, never rebuilt, so that coming back finds the chat open, the list's
 * scroll, its find text and its pages shown, and a new chat's pick and typed text as they were; the
 * Environments popup closes as Chat goes out of sight, as New chat's modal does in picker.spec.ts.
 * That no chat is in view while Chat is out of sight, a reply that ends then marking its chat until
 * Chat shows it at its end again, is tab.spec.ts's. The Projects screen behind Chat is the tab's
 * spec's and the beat's.
 *
 * The worker's backend holds every chat its earlier specs made, everyone's, so a spec names its
 * chats uniquely and finds them by their unique word.
 */

import type { ListLoadingTestEvent } from '@/lib/test/test-events';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';

test.describe('Chat out of sight', () => {
  test('is hidden and never rebuilt: coming back finds the chat open, the list’s scroll, its find text and its pages, and a new chat’s pick and typed text; the Environments popup closes as it goes', { tag: '@flow' }, async ({
    page,
    people,
    shell,
    around,
    chatScreen,
    standaloneChats,
  }) => {
    await people.signIn();
    const token = makeUnique('kept');
    const ids: string[] = [];
    for (let n = 1; n <= 21; n++) ids.push((await standaloneChats.post({ kind: 'pilot', words: `${token} chat ${n}` })).id);
    await chatScreen.open();
    const list = chatScreen.list;
    // The rows of every chat stand until the find's are read, twenty of them as well, and a press on their "<n> more"
    // brings none of the find's.
    await list.find.fill(token);
    await waitTestEvent<ListLoadingTestEvent>(
      page,
      'list_loading',
      (event) => event.scope === 'chats.list' && event.phase === 'ready' && event.metadata?.find === token,
    );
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

    await around.projectsEntry.click();
    await expect(chatScreen.root).toBeHidden();
    await expect(chatScreen.root).toHaveAttribute('inert', '');
    await expect(shell.app).toBeVisible();

    await around.chatEntry.click();
    await expect(page).toHaveURL(`/projects/chat/${ids[0]!}`);
    await expect(chatScreen.root).toBeVisible();
    await expect(chatScreen.root).toHaveAttribute('data-marked', 'yes');
    await expect(list.find).toHaveValue(token);
    await expect(list.rows).toHaveCount(21);
    await expect(list.selected()).toHaveAttribute('data-chat-id', ids[0]!);
    expect(await pane.evaluate((view) => view.scrollTop)).toBe(scrolled);

    // A new chat's pick and its typed text, by the tab and by Forward; the popup open as Chat goes, no press in the page, is closed then.
    await list.newChat.click();
    await chatScreen.modal.pilot.click();
    await chatScreen.chat.field.fill('Pack the stove.');
    await around.projectsEntry.click();
    await expect(chatScreen.root).toBeHidden();
    await around.chatEntry.click();
    await expect(page).toHaveURL('/projects/chat/new');
    await expect(chatScreen.linePilot).toBeVisible();
    await chatScreen.chat.expectWords('Pack the stove.');
    await list.envs.click();
    await expect(chatScreen.popup.root).toBeVisible();
    await page.goBack();
    await expect(chatScreen.root).toBeHidden();
    await page.goForward();
    await expect(chatScreen.root).toBeVisible();
    await expect(chatScreen.popup.root).toHaveCount(0);
    await expect(chatScreen.linePilot).toBeVisible();
    await chatScreen.chat.expectWords('Pack the stove.');
  });
});
