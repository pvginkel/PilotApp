/**
 * Chat's addresses off a phone (F175.2, F160.3): `/projects/chat` opens the chat last open in this
 * browser, else a new chat, its entry replaced by that address, and Chat's tab enters there; the
 * chat last open is kept in the browser, a new chat's page among what it can be, each browser's own;
 * an address naming a chat Pilot does not hold reads as `/projects/chat`, with no message; a Chat
 * address opened cold loads Chat with the Projects screen behind it, the project the browser
 * remembers; and a reload keeps the address. Into the open page they are typed as a person can type
 * them there without loading it, `#chat/…` behind the address that it is at
 * (tests/shell/addresses.spec.ts).
 *
 * The worker's backend holds every chat its earlier specs made, everyone's, so a spec names its
 * chats uniquely.
 */

import { randomUUID } from 'node:crypto';
import type { Page } from '@playwright/test';
import type { Controller } from '../support/controller';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { projectAddress } from '../support/projects';
import { text } from '../chat/chat-tab/support';

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The party's reply in the session's turn: its words, then the turn's end. */
async function reply(controller: Controller, envId: string, session: string, words: string): Promise<void> {
  await controller.play(envId, session, [text(makeUnique('reply'), words)]);
  await controller.finish(envId, session, 'success', words);
}

/** Types `hash` into the address bar of the page as it stands, a new entry. */
const typeHash = (page: Page, hash: string) => page.evaluate((typed) => (location.hash = typed), hash);

test.describe("Chat's addresses", () => {
  test('`/projects/chat` opens the chat last open in this browser, else a new chat, its entry replaced; Chat’s tab enters there, after a reload too; a new chat’s page is the chat last open in its turn', { tag: '@flow' }, async ({
    page,
    people,
    controller,
    chats,
    shell,
    chatScreen,
    standaloneChats,
  }) => {
    await people.signIn();
    const { chat, session } = await standaloneChats.pilot(makeUnique('Which lake?'));
    await reply(controller, chats.store, session, 'The blue one.');
    await shell.open('/');
    await expect(shell.chatTab).toBeVisible();

    // None open in this browser yet: a new chat, in the entry of the address typed.
    let entries = await historyLength(page);
    await typeHash(page, '#chat/');
    await expect(page).toHaveURL('/projects/chat/new');
    await expect(chatScreen.title).toHaveText('New chat');
    expect(await historyLength(page)).toBe(entries + 1);

    // A chat opened is the chat last open: Chat's address opens it, in its own entry.
    await chatScreen.list.row(chat.id).click();
    await expect(chatScreen.chat.texts).toHaveText(['The blue one.']);
    await shell.projectsTab.click();
    entries = await historyLength(page);
    await typeHash(page, '#chat/');
    await expect(page).toHaveURL(`/projects/chat/${chat.id}`);
    await expect(chatScreen.list.selected()).toHaveAttribute('data-chat-id', chat.id);
    expect(await historyLength(page)).toBe(entries + 1);

    // Kept in the browser: after a reload, Chat's tab enters there.
    await shell.projectsTab.click();
    await page.reload();
    await shell.chatTab.click();
    await expect(page).toHaveURL(`/projects/chat/${chat.id}`);
    await expect(chatScreen.chat.texts).toHaveText(['The blue one.']);

    // A new chat opened by New chat's pick is the chat last open in its turn.
    await chatScreen.list.newChat.click();
    await chatScreen.modal.pilot.click();
    await expect(page).toHaveURL('/projects/chat/new');
    await shell.projectsTab.click();
    await page.reload();
    await shell.chatTab.click();
    await expect(page).toHaveURL('/projects/chat/new');
    await expect(chatScreen.title).toHaveText('New chat');
  });

  test('the chat last open is each browser’s own', { tag: '@persist' }, async ({ page, browser, frontendUrl, people, controller, chats, chatScreen, standaloneChats }) => {
    await people.signIn();
    const { chat, session } = await standaloneChats.pilot(makeUnique('Which lake?'));
    await reply(controller, chats.store, session, 'The blue one.');
    await chatScreen.open();
    await chatScreen.list.row(chat.id).click();
    await expect(chatScreen.chat.texts).toHaveText(['The blue one.']);

    // Another browser of the person's, signed in as they are, keeps none of this one's.
    const { cookies } = await page.context().storageState();
    const other = await browser.newContext({ baseURL: frontendUrl, storageState: { cookies, origins: [] } });
    const there = await other.newPage();
    await there.goto('/projects/chat');
    await expect(there).toHaveURL('/projects/chat/new');
    await expect(there.getByTestId('chats.title')).toHaveText('New chat');
    await other.close();
  });

  test('an address naming a chat Pilot does not hold reads as `/projects/chat`, its entry replaced, with no message', { tag: '@wire' }, async ({
    page,
    people,
    controller,
    chats,
    shell,
    chatScreen,
    standaloneChats,
    toastHelper,
    routeGuard,
  }) => {
    await people.signIn();
    const { chat, session } = await standaloneChats.pilot(makeUnique('Which lake?'));
    await reply(controller, chats.store, session, 'The blue one.');
    await chatScreen.open();

    // None open before: a new chat.
    let entries = await historyLength(page);
    await typeHash(page, `#chat/${randomUUID()}`);
    await expect(page).toHaveURL('/projects/chat/new');
    expect(await historyLength(page)).toBe(entries + 1);
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(chatScreen.picker.root).toBeVisible();

    // The chat last open, for an id Pilot does not hold and for one that is no id at all.
    await chatScreen.list.row(chat.id).click();
    await expect(chatScreen.chat.texts).toHaveText(['The blue one.']);
    routeGuard.givenForAnId('no-such-chat');
    for (const named of [randomUUID(), 'no-such-chat']) {
      entries = await historyLength(page);
      await typeHash(page, `#chat/${named}`);
      await expect(page).toHaveURL(`/projects/chat/${chat.id}`);
      expect(await historyLength(page)).toBe(entries + 1);
      await expect(chatScreen.list.selected()).toHaveAttribute('data-chat-id', chat.id);
      await expect(chatScreen.chat.texts).toHaveText(['The blue one.']);
    }

    // Opened cold, the same.
    await shell.open(`/projects/chat/${randomUUID()}`);
    await expect(page).toHaveURL(`/projects/chat/${chat.id}`);
    await expect(chatScreen.chat.texts).toHaveText(['The blue one.']);
    await expect(chatScreen.root.getByTestId('chat.failed')).toHaveCount(0);
    expect(await toastHelper.getAllToastTexts()).toEqual([]);
  });

  test('a Chat address opened cold loads Chat with the Projects screen behind it, the project the browser remembers; a reload keeps the address', { tag: ['@core', '@flow'] }, async ({
    page,
    people,
    projects,
    controller,
    chats,
    shell,
    timeline,
    chatScreen,
    standaloneChats,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Behind'), members: [me.handle!] });
    const { chat, session } = await standaloneChats.pilot(makeUnique('Which lake?'));
    await reply(controller, chats.store, session, 'The blue one.');
    await timeline.open(project);

    await shell.open(`/projects/chat/${chat.id}`);
    await expect(page).toHaveURL(`/projects/chat/${chat.id}`);
    await expect(chatScreen.list.selected()).toHaveAttribute('data-chat-id', chat.id);
    await expect(chatScreen.chat.texts).toHaveText(['The blue one.']);
    await expect(shell.app).toBeHidden();
    await expect(shell.chatTab).toHaveAttribute('aria-current', 'page');

    await page.reload();
    await expect(page).toHaveURL(`/projects/chat/${chat.id}`);
    await expect(chatScreen.chat.texts).toHaveText(['The blue one.']);

    await shell.projectsTab.click();
    await expect(page).toHaveURL(projectAddress(project));
    await expect(timeline.root).toBeVisible();
    await page.goBack();
    await expect(chatScreen.root).toBeVisible();
    await expect(chatScreen.list.selected()).toHaveAttribute('data-chat-id', chat.id);
  });
});
