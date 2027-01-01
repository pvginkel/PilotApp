/**
 * Chat on a phone (F175.4 to F175.6, F178.5), against chats made through Chat's own routes, their
 * replies played on the fake: Chat's history over the home's, Chat's tab a new entry, Projects' tab
 * Back to the home and Back from the home leaving the app; a Chat address opened cold lying on the
 * home, one typed into a page already open on that page; a chat's view an entry over the list, which
 * keeps its scroll while a view lies over it (F175.3), the home's tab line out of view; and a reply
 * marking its row and Chat's tab while the list shows, nothing in sight while a view shows. The tab
 * line as it is drawn, its dot with it, is home-tabs.browser.test.tsx's, and Chat's list as a page of
 * the home chat-list.browser.test.tsx's.
 *
 * The worker's backend holds every chat its earlier specs made, everyone's, so a spec reads the rows
 * it made, which stand first, being the newest.
 */

import type { Locator, Page } from '@playwright/test';
import type { Controller } from '../support/controller';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { text } from '../chat/chat-tab/support';

const PHONE = { width: 390, height: 844 };

/** A page outside the app, which Back past the home shows. */
const OUTSIDE = '/manifest.json';

/** The box of `locator`, in the window's pixels. */
const box = async (locator: Locator) => (await locator.boundingBox())!;

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The party's reply in the session's turn: its words, then the turn's end. */
async function reply(controller: Controller, envId: string, session: string, words: string): Promise<void> {
  await controller.play(envId, session, [text(makeUnique('reply'), words)]);
  await controller.finish(envId, session, 'success', words);
}

test.use({ viewport: PHONE, hasTouch: true });

test.describe("The home's tab line", () => {
  test("Chat's tab on the home is a new entry over it, Projects' tab on Chat's list Back to the home; Back from the list shows the home, and Back there leaves the app", { tag: ['@core', '@flow'] }, async ({
    people,
    shell,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    await page.goto(OUTSIDE);
    await shell.open('/');
    const length = await historyLength(page);

    await expect(shell.homeProjectsTab).toHaveAttribute('aria-selected', 'true');
    const line = await box(shell.homeTabs);
    await shell.homeChatTab.click();
    await expect(page).toHaveURL('/projects/chat');
    await expect(chatScreen.list.root).toBeVisible();
    // The line stands on both where it stood.
    await expect(shell.homeChatTab).toHaveAttribute('aria-selected', 'true');
    expect(await box(shell.homeTabs)).toEqual(line);
    await expect(shell.home).toBeHidden();
    expect(await historyLength(page)).toBe(length + 1);

    await shell.homeProjectsTab.click();
    await expect(page).toHaveURL('/projects');
    await expect(shell.home).toBeVisible();
    await expect(chatScreen.root).toBeHidden();
    await page.goForward();
    await expect(chatScreen.list.root).toBeVisible();

    await page.goBack();
    await expect(shell.home).toBeVisible();
    await page.goBack();
    await expect(page).toHaveURL(OUTSIDE);
  });
});

test.describe("Chat's list on a phone", () => {
  test('a row opens its chat as a view over the list, which Back takes off', { tag: '@flow' }, async ({ people, chats, controller, shell, chatScreen, standaloneChats, page }) => {
    await people.signIn();
    const { chat, session } = await standaloneChats.pilot(makeUnique('Which lake?'));
    await reply(controller, chats.store, session, 'The blue one.');
    await chatScreen.open();
    const length = await historyLength(page);

    await chatScreen.list.row(chat.id).click();
    await expect(page).toHaveURL(`/projects/chat/${chat.id}`);
    await expect(chatScreen.chat.replies.last()).toContainText('The blue one.');
    expect(await box(chatScreen.conversation)).toEqual(await box(chatScreen.root));
    await expect(chatScreen.list.root).toBeHidden();
    await expect(shell.homeTabs).toHaveCount(0);
    expect(await historyLength(page)).toBe(length + 1);
    await expect(chatScreen.list.selected()).toHaveCount(0);

    await page.goBack();
    await expect(chatScreen.list.root).toBeVisible();
    await expect(chatScreen.conversation).toHaveCount(0);
    await chatScreen.list.row(chat.id).click();
    await chatScreen.back.click();
    await expect(chatScreen.list.root).toBeVisible();
    expect(await historyLength(page)).toBe(length + 1);
  });

  test("keeps its scroll while a view lies over it: a chat's, the picker's, a new chat's and the popup's screen", { tag: '@flow' }, async ({
    people,
    chats,
    chatScreen,
    standaloneChats,
    page,
  }) => {
    await people.signIn();
    await chats.stock();
    const ids: string[] = [];
    for (let n = 1; n <= 14; n++) ids.push((await standaloneChats.post({ kind: 'pilot', words: makeUnique(`Row ${n}`) })).id);
    await chatScreen.open();
    const list = chatScreen.list;

    // The list scrolled to a row of its middle, in view to be pressed where it stands.
    const row = list.row(ids[6]!);
    const pane = list.root.locator('.cl-scroll');
    await row.evaluate((row) => row.scrollIntoView({ block: 'center' }));
    await expect(row).toBeInViewport();
    const scrolled = await pane.evaluate((view) => view.scrollTop);
    expect(scrolled).toBeGreaterThan(0);
    const kept = async () => {
      await expect(list.root).toBeVisible();
      expect(await pane.evaluate((view) => view.scrollTop)).toBe(scrolled);
    };

    // A chat's view, Back taking it off.
    await row.click();
    await expect(page).toHaveURL(`/projects/chat/${ids[6]!}`);
    await expect(list.root).toBeHidden();
    await page.goBack();
    await kept();

    // The picker's view, Back taking it off; a new chat's view its pick opens, its arrow showing the list.
    await list.newChat.click();
    await expect(chatScreen.modal.root).toBeVisible();
    await expect(list.root).toBeHidden();
    await page.goBack();
    await kept();
    await list.newChat.click();
    await chatScreen.modal.pilot.click();
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(list.root).toBeHidden();
    await chatScreen.back.click();
    await kept();

    // The Environments popup's screen, Back taking it off.
    await list.envs.click();
    await expect(chatScreen.popup.root).toBeVisible();
    await expect(list.root).toBeHidden();
    await page.goBack();
    await kept();
  });
});

test.describe("Chat's history on a phone", () => {
  test('a Chat address opened cold lies on the home, Back from it the home and Back there leaving the app', { tag: '@flow' }, async ({ people, chatScreen, shell, page }) => {
    await people.signIn();
    await page.goto(OUTSIDE);
    await page.goto('/projects/chat');
    await expect(chatScreen.list.root).toBeVisible();

    await page.goBack();
    await expect(page).toHaveURL('/projects');
    await expect(shell.home).toBeVisible();
    await page.goBack();
    await expect(page).toHaveURL(OUTSIDE);
  });

  test("a chat's address opened cold lies on the home, its arrow showing the list in its place", { tag: '@flow' }, async ({ people, chats, controller, chatScreen, shell, standaloneChats, page }) => {
    await people.signIn();
    const { chat, session } = await standaloneChats.pilot(makeUnique('Which tent?'));
    await reply(controller, chats.store, session, 'The green one.');
    await page.goto(OUTSIDE);
    await page.goto(`/projects/chat/${chat.id}`);
    await expect(chatScreen.title).toHaveText(chat.title);

    await chatScreen.back.click();
    await expect(page).toHaveURL('/projects/chat');
    await expect(chatScreen.list.root).toBeVisible();
    await page.goBack();
    await expect(shell.home).toBeVisible();
    await page.goBack();
    await expect(page).toHaveURL(OUTSIDE);
  });

  test('a Chat address typed into a page already open lies on that page, Back from it showing the page that was open', { tag: '@flow' }, async ({
    people,
    projects,
    timeline,
    chatScreen,
    page,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Typed'), members: [me.handle!] });
    await timeline.open(project);
    const at = page.url();

    await page.goto(`${at}#chat/`);
    await expect(chatScreen.list.root).toBeVisible();
    await page.goBack();
    await expect(page).toHaveURL(at);
    await expect(chatScreen.root).toBeHidden();
    await expect(timeline.root).toBeVisible();
  });
});

test.describe('The dot on a phone', () => {
  test('a reply that lands while the list shows marks its row and the tab; one that ends while a view shows marks nothing in sight until the list shows again', { tag: '@live' }, async ({
    people,
    controller,
    chats,
    shell,
    chatScreen,
    standaloneChats,
    deploymentSse,
  }) => {
    await people.signIn();
    const seenOne = await standaloneChats.pilot(makeUnique('Which lake?'));
    await reply(controller, chats.store, seenOne.session, 'The blue one.');
    const inView = await standaloneChats.pilot(makeUnique('Which tent?'));
    const onList = await standaloneChats.pilot(makeUnique('Which stove?'));
    await chatScreen.open();
    await deploymentSse.ensureConnected();
    const list = chatScreen.list;

    // Its chat seen in its view: no dot on the list or the tab after it.
    const seen = chatScreen.chat.acted('read');
    await list.row(seenOne.chat.id).click();
    await seen;
    await chatScreen.back.click();
    await expect(list.part(seenOne.chat.id, 'unread')).toHaveCount(0);
    await expect(shell.homeChatDot).toHaveCount(0);

    // A reply ending while a view shows: nothing in sight marked.
    await list.row(seenOne.chat.id).click();
    await expect(chatScreen.title).toHaveText(seenOne.chat.title);
    await reply(controller, chats.store, inView.session, 'The green one.');
    await expect.poll(async () => (await standaloneChats.get(inView.chat.id)).unread).toBe(true);
    await expect(shell.homeChatDot).toHaveCount(0);
    await expect(chatScreen.root.locator('.unread:visible')).toHaveCount(0);

    // The list again: its row and the tab marked.
    await chatScreen.back.click();
    await expect(list.part(inView.chat.id, 'unread')).toBeVisible();
    await expect(shell.homeChatDot).toBeVisible();

    // A reply landing while the list shows marks its row.
    await reply(controller, chats.store, onList.session, 'The red one.');
    await expect(list.part(onList.chat.id, 'unread')).toBeVisible();
  });
});
