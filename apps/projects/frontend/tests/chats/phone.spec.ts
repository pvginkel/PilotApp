/**
 * Chat on a phone (F175.4 to F175.6, F178.5), against chats made through Chat's own routes, their
 * replies played on the fake: Chat's history over the home's, a press on Chat's entry in the shell's
 * navigation a new entry of the history, one on Projects' Back to the home and Back from the home leaving
 * the app; a Chat address opened cold lying on the home, one typed into a page already open on that page;
 * a chat's view an entry over the list, which keeps its scroll while a view lies over it (F175.3), as the
 * home's does under Chat; and a reply marking its row and Chat's entry while the list shows, nothing in
 * sight while a view shows. The navigation stands on the home and on Chat's list, Pilot's bar on the home
 * alone. The navigation as it is drawn, its dot with it, is Core's entries.browser.test.tsx's, and Chat's
 * list as a page of the home chat-list.browser.test.tsx's.
 *
 * The worker's backend holds every chat its earlier specs made, everyone's, so a spec reads the rows
 * it made, which stand first, being the newest.
 */

import type { Locator } from '@playwright/test';
import type { Controller } from '../support/controller';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { historyLength } from '../support/history';
import { text } from '../chat/chat-tab/support';

const PHONE = { width: 390, height: 844 };

/** A page outside the app, which Back past the home shows. */
const OUTSIDE = '/manifest.json';

/** The box of `locator`, in the window's pixels. */
const box = async (locator: Locator) => (await locator.boundingBox())!;

/** The party's reply in the session's turn: its words, then the turn's end. */
async function reply(controller: Controller, envId: string, session: string, words: string): Promise<void> {
  await controller.play(envId, session, [text(makeUnique('reply'), words)]);
  await controller.finish(envId, session, 'success', words);
}

test.use({ viewport: PHONE, hasTouch: true });

/** Scrolls `view` to its end, and answers how far that is. */
const toTheEnd = (view: Locator) =>
  view.evaluate((view) => {
    view.scrollTop = view.scrollHeight;
    return view.scrollTop;
  });

/** Waits for `view` to stand `scrolled` far: the shell's parts over and under it come a moment after it shows. */
async function standsAt(view: Locator, scrolled: number): Promise<void> {
  await expect(view).toBeVisible();
  await expect.poll(() => view.evaluate((view) => view.scrollTop)).toBe(scrolled);
}

test.describe("The shell's navigation on a phone", () => {
  test("Chat's entry on the home is a new entry of the history over it, Projects' on Chat's list Back to the home; Back from the list shows the home, and Back there leaves the app", { tag: ['@core', '@flow'] }, async ({
    people,
    shell,
    around,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    await page.goto(OUTSIDE);
    await shell.open('/');
    const length = await historyLength(page);

    await expect(around.projectsTab).toHaveAttribute('aria-selected', 'true');
    await expect(around.homeHead).toBeVisible();
    const line = await box(around.tabs);
    await around.chatTab.click();
    await expect(page).toHaveURL('/projects/chat');
    await expect(chatScreen.list.root).toBeVisible();
    // The line stands on both where it stood.
    await expect(around.chatTab).toHaveAttribute('aria-selected', 'true');
    expect(await box(around.tabs)).toEqual(line);
    await expect(shell.home).toBeHidden();
    await expect(around.homeHead).toHaveCount(0);
    expect(await historyLength(page)).toBe(length + 1);

    await around.projectsTab.click();
    await expect(page).toHaveURL('/projects');
    await expect(shell.home).toBeVisible();
    await expect(around.homeHead).toBeVisible();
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
  test('a row opens its chat as a view over the list, which Back takes off', { tag: '@flow' }, async ({ people, chats, controller, around, chatScreen, standaloneChats, page }) => {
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
    await expect(around.tabs).toHaveCount(0);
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

  test("keeps its scroll while a view lies over it, at its end too, which the page without the navigation moves: a chat's, the picker's, a new chat's and the popup's screen", { tag: '@flow' }, async ({
    people,
    chats,
    around,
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

    // The list scrolled to its end, a row of it in view to be pressed where it stands.
    const row = list.row(ids[0]!);
    const pane = list.root.locator('.cl-scroll');
    await expect(row).toBeAttached();
    await expect(around.tabs).toBeVisible();
    const scrolled = await toTheEnd(pane);
    await expect(row).toBeInViewport();
    expect(scrolled).toBeGreaterThan(0);
    const kept = () => standsAt(pane, scrolled);

    // A chat's view, Back taking it off.
    await row.click();
    await expect(page).toHaveURL(`/projects/chat/${ids[0]!}`);
    await expect(list.root).toBeHidden();
    await page.goBack();
    await kept();

    // The picker's view, Back taking it off; a new chat's view its pick opens, its arrow showing the list.
    await list.newChat.click();
    await expect(chatScreen.modal.root).toBeVisible();
    await expect(list.root).toBeHidden();
    await expect(around.tabs).toHaveCount(0);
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
    await expect(around.tabs).toHaveCount(0);
    await page.goBack();
    await kept();
  });
});

test("The home's list keeps its scroll under Chat, at its end too", { tag: '@flow' }, async ({ people, projects, projectList, shell, around, chatScreen }) => {
  const me = await people.signIn();
  const names = Array.from({ length: 14 }, (_, index) => makeUnique(`Row ${index}`));
  for (const name of names) await projects.make({ name, members: [me.handle!] });
  await shell.open('/');
  for (const name of names) await expect(projectList.tab(name)).toBeAttached();
  await expect(around.homeHead).toBeVisible();
  await expect(around.tabs).toBeVisible();
  const scrolled = await toTheEnd(shell.homeList);
  expect(scrolled).toBeGreaterThan(0);

  await around.chatTab.click();
  await chatScreen.list.newChat.click();
  await chatScreen.modal.pilot.click();
  await expect(chatScreen.title).toHaveText('New chat');
  await expect(around.tabs).toHaveCount(0);
  await chatScreen.back.click();
  await around.projectsTab.click();
  await standsAt(shell.homeList, scrolled);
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
  test('a reply that lands while the list shows marks its row and Chat’s entry; one that ends while a view shows marks nothing in sight until the list shows again', { tag: '@live' }, async ({
    people,
    controller,
    chats,
    around,
    chatScreen,
    standaloneChats,
    hearing,
  }) => {
    await people.signIn();
    const seenOne = await standaloneChats.pilot(makeUnique('Which lake?'));
    await reply(controller, chats.store, seenOne.session, 'The blue one.');
    const inView = await standaloneChats.pilot(makeUnique('Which tent?'));
    const onList = await standaloneChats.pilot(makeUnique('Which stove?'));
    await chatScreen.open();
    await hearing.settled();
    const list = chatScreen.list;

    // Its chat seen in its view: no dot on the list or the entry after it.
    const seen = chatScreen.chat.acted('read');
    await list.row(seenOne.chat.id).click();
    await seen;
    await chatScreen.back.click();
    await expect(list.part(seenOne.chat.id, 'unread')).toHaveCount(0);
    await expect(around.chatTabDot).toHaveCount(0);

    // A reply ending while a view shows: nothing in sight marked.
    await list.row(seenOne.chat.id).click();
    await expect(chatScreen.title).toHaveText(seenOne.chat.title);
    await reply(controller, chats.store, inView.session, 'The green one.');
    await expect.poll(async () => (await standaloneChats.get(inView.chat.id)).unread).toBe(true);
    await expect(around.chatTabDot).toHaveCount(0);
    await expect(chatScreen.root.locator('.unread:visible')).toHaveCount(0);

    // The list again: its row and the entry marked.
    await chatScreen.back.click();
    await expect(list.part(inView.chat.id, 'unread')).toBeVisible();
    await expect(around.chatTabDot).toBeVisible();

    // A reply landing while the list shows marks its row.
    await reply(controller, chats.store, onList.session, 'The red one.');
    await expect(list.part(onList.chat.id, 'unread')).toBeVisible();
  });
});
