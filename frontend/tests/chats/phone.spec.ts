/**
 * Chat on a phone (F175.4 to F175.6, F178.1, F178.2, F178.5), against chats made through Chat's own
 * routes, their replies played on the fake: the home's tab line at the foot of the home and of
 * Chat's list, Projects and Chat each its icon over its name, Chat's dot on its icon's corner in the
 * primary, out of view wherever a view lies over them; Chat's list a page of the home, its head in
 * the home's form standing while the rows scroll, the find field scrolling with them, the rows across
 * the page on its background, at most two avatars a row, keeping its scroll while a view lies over
 * it (F175.3); Chat's history over the home's, Chat's tab a new entry, Projects' tab Back to the home
 * and Back from the home leaving the app; a Chat address opened cold lying on the home, one typed
 * into a page already open on that page; a chat's view an entry over the list; and a reply marking
 * its row while the list shows, nothing in sight while a view shows.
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
  test("stands at the home's foot and at Chat's list's, Projects and Chat each its icon over its name, the one showing on its pill; out of view under a view", { tag: '@core' }, async ({
    people,
    shell,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    await shell.open('/');

    // At the home's foot, across it: Projects showing, then Chat, and no other screen.
    const tabs = shell.homeTabs;
    await expect(tabs.getByRole('tab')).toHaveText(['Projects', 'Chat']);
    await expect(shell.homeProjectsTab).toHaveAttribute('aria-selected', 'true');
    await expect(shell.homeChatTab).toHaveAttribute('aria-selected', 'false');
    const line = await box(tabs);
    expect(line.width).toBe(PHONE.width);
    expect(line.y + line.height).toBe(PHONE.height);
    expect((await box(shell.homeList)).y + (await box(shell.homeList)).height).toBeLessThanOrEqual(line.y);
    await expect(shell.homeProjectsTab.locator('svg path').first()).toHaveAttribute('d', 'M3 7V5a2 2 0 0 1 2-2h2');
    await expect(shell.homeChatTab.locator('svg')).toHaveClass(/lucide-message-square-text\b/);
    const [icon, name] = [await box(shell.homeChatTab.locator('svg')), await box(shell.homeChatTab)];
    expect(icon.y).toBeLessThan(name.y + name.height / 2);
    await expect(page.getByTestId('shell.screens.dashboard')).toHaveCount(0);
    await expect(shell.homeProjectsTab).toHaveClass(/\bon\b/);
    await expect(shell.homeChatTab).not.toHaveClass(/\bon\b/);

    // On Chat's list, Chat showing.
    await shell.homeChatTab.click();
    await expect(chatScreen.list.root).toBeVisible();
    await expect(shell.homeChatTab).toHaveAttribute('aria-selected', 'true');
    await expect(shell.homeChatTab).toHaveClass(/\bon\b/);
    expect(await box(shell.homeTabs)).toEqual(line);

    // Out of view under a view: the picker's, the popup's screen, a new chat's.
    await chatScreen.list.newChat.click();
    await expect(chatScreen.modal.root).toBeVisible();
    await expect(shell.homeTabs).toHaveCount(0);
    await chatScreen.modal.pilot.click();
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(shell.homeTabs).toHaveCount(0);
    await page.goBack();
    await chatScreen.list.envs.click();
    await expect(chatScreen.popup.root).toBeVisible();
    await expect(shell.homeTabs).toHaveCount(0);
    await page.goBack();
    await expect(shell.homeTabs).toBeVisible();
  });

  test("Chat's tab on the home is a new entry over it, Projects' tab on Chat's list Back to the home; Back from the list shows the home, and Back there leaves the app", async ({
    people,
    shell,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    await page.goto(OUTSIDE);
    await shell.open('/');
    const length = await historyLength(page);

    await shell.homeChatTab.click();
    await expect(page).toHaveURL(/\/#chat\/$/);
    await expect(chatScreen.list.root).toBeVisible();
    await expect(shell.home).toBeHidden();
    expect(await historyLength(page)).toBe(length + 1);

    await shell.homeProjectsTab.click();
    await expect(page).toHaveURL('/');
    await expect(shell.home).toBeVisible();
    await expect(chatScreen.root).toBeHidden();
    await page.goForward();
    await expect(chatScreen.list.root).toBeVisible();

    await page.goBack();
    await expect(shell.home).toBeVisible();
    await page.goBack();
    await expect(page).toHaveURL(OUTSIDE);
  });

  test("Chat's dot stands on its icon's corner in the primary while a chat holds a reply unseen", async ({ people, controller, chats, shell, standaloneChats }) => {
    await people.signIn();
    const { chat, session } = await standaloneChats.pilot(makeUnique('Is the stove packed?'));
    await reply(controller, chats.store, session, 'It is.');
    await expect.poll(async () => (await standaloneChats.get(chat.id)).unread).toBe(true);

    await shell.open('/');
    await expect(shell.homeChatDot).toBeVisible();
    await expect(shell.homeChatTab).toHaveAccessibleName('Chat, a reply unread');
    const primary = await shell.homeHead.evaluate((head) => getComputedStyle(head).backgroundColor);
    await expect(shell.homeChatDot).toHaveCSS('background-color', primary);
    const [dot, pill] = [await box(shell.homeChatDot), await box(shell.homeChatTab.locator('.pill'))];
    expect(dot.y).toBeLessThan(pill.y + pill.height / 2);
    expect(dot.x).toBeGreaterThan(pill.x + pill.width / 2);
    await expect(shell.homeProjectsTab.getByTestId('home.tabs.projects.unread')).toHaveCount(0);
  });
});

test.describe("Chat's list on a phone", () => {
  test("is a page of the home: its head in the home's form standing while the rows scroll, the find field scrolling with them, the rows across the page on its background", async ({
    people,
    chats,
    shell,
    chatScreen,
    standaloneChats,
  }) => {
    await people.signIn();
    await chats.stock();
    for (let n = 1; n <= 14; n++) await standaloneChats.post({ kind: 'pilot', words: makeUnique(`Row ${n}`) });
    await chatScreen.open();
    const list = chatScreen.list;
    await expect(list.rows.first()).toBeVisible();

    // Its head: the home's block of colour, "Chat", New chat and KubeCoder's icon, white on it.
    await shell.homeProjectsTab.click();
    const home = await shell.homeHead.evaluate((head) => {
      const style = getComputedStyle(head);
      return { background: style.backgroundColor, colour: style.color, height: head.getBoundingClientRect().height };
    });
    await shell.homeChatTab.click();
    await expect(list.head).toHaveText('Chat');
    await expect(list.head).toHaveCSS('background-color', home.background);
    await expect(list.head.locator('h1')).toHaveCSS('color', home.colour);
    expect((await box(list.head)).height).toBe(home.height);
    await expect(list.newChat).toHaveAttribute('title', 'New chat');
    await expect(list.envs).toHaveAttribute('title', 'Environments');
    await expect(list.newChat).toHaveCSS('color', home.colour);
    await expect(list.envs).toHaveCSS('color', home.colour);
    expect((await box(list.newChat)).y).toBeLessThan((await box(list.find)).y);
    await expect(chatScreen.head).toHaveCount(0);

    // Across the page on its background, with no divider.
    const pane = await box(list.root);
    expect([pane.x, pane.width]).toEqual([0, PHONE.width]);
    await expect(list.divider).toHaveCount(0);
    const page = await chatScreen.root.evaluate((section) => getComputedStyle(section).backgroundColor);
    await expect(list.root).toHaveCSS('background-color', page);
    await expect(list.rows.first()).toHaveCSS('background-color', page);
    expect((await box(list.rows.first())).width).toBe(PHONE.width);

    // The rows scroll under the head, the find field with them.
    const head = await box(list.head);
    await list.root.locator('.cl-scroll').evaluate((pane) => pane.scrollBy({ top: 300 }));
    await expect(list.find).not.toBeInViewport();
    expect(await box(list.head)).toEqual(head);
    expect((await box(shell.homeTabs)).y + (await box(shell.homeTabs)).height).toBe(PHONE.height);
  });

  test('a row shows at most two avatars, where more than two are in the chat the first person’s and "+N" for the rest', async ({
    people,
    controller,
    chats,
    chatScreen,
    standaloneChats,
  }) => {
    await people.signIn({ name: 'Riley Invented' });
    const bea = await chats.other('Bea Invented', makeUnique('b', 8));
    const cara = await chats.other('Cara Invented', makeUnique('c', 8));
    const { chat, session } = await standaloneChats.pilot(makeUnique('Who brings the map?'), bea);
    await controller.finish(chats.store, session, 'success', 'Bea does.');
    await expect.poll(async () => (await standaloneChats.get(chat.id)).answering).toBe(false);
    await cara.sendChat(chat.id, 'And the compass?');
    await chats.working(session);
    await controller.finish(chats.store, session, 'success', 'Cara does.');
    await expect.poll(async () => (await standaloneChats.get(chat.id)).answering).toBe(false);

    // Two in it: both.
    await chatScreen.open();
    const faces = chatScreen.list.part(chat.id, 'people');
    await expect(faces.locator('.avatar')).toHaveText(['BI', 'CI']);

    // Three: the first person's and "+2", the rest's names its tooltip.
    await standaloneChats.send(chat.id, 'And the tent?');
    await expect(faces.locator('.avatar')).toHaveText(['BI', '+2']);
    await expect(chatScreen.list.part(chat.id, 'people.more')).toHaveAttribute('title', 'Cara Invented, Riley Invented');
  });

  test('a row opens its chat as a view over the list, which Back takes off', async ({ people, chats, controller, shell, chatScreen, standaloneChats, page }) => {
    await people.signIn();
    const { chat, session } = await standaloneChats.pilot(makeUnique('Which lake?'));
    await reply(controller, chats.store, session, 'The blue one.');
    await chatScreen.open();
    const length = await historyLength(page);

    await chatScreen.list.row(chat.id).click();
    await expect(page).toHaveURL(new RegExp(`#chat/${chat.id}$`));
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

  test("keeps its scroll while a view lies over it: a chat's, the picker's, a new chat's and the popup's screen", async ({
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
    await expect(page).toHaveURL(new RegExp(`#chat/${ids[6]!}$`));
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
  test('a Chat address opened cold lies on the home, Back from it the home and Back there leaving the app', async ({ people, chatScreen, shell, page }) => {
    await people.signIn();
    await page.goto(OUTSIDE);
    await page.goto('/#chat/');
    await expect(chatScreen.list.root).toBeVisible();

    await page.goBack();
    await expect(page).toHaveURL('/');
    await expect(shell.home).toBeVisible();
    await page.goBack();
    await expect(page).toHaveURL(OUTSIDE);
  });

  test("a chat's address opened cold lies on the home, its arrow showing the list in its place", async ({ people, chats, controller, chatScreen, shell, standaloneChats, page }) => {
    await people.signIn();
    const { chat, session } = await standaloneChats.pilot(makeUnique('Which tent?'));
    await reply(controller, chats.store, session, 'The green one.');
    await page.goto(OUTSIDE);
    await page.goto(`/#chat/${chat.id}`);
    await expect(chatScreen.title).toHaveText(chat.title);

    await chatScreen.back.click();
    await expect(page).toHaveURL(/\/#chat\/$/);
    await expect(chatScreen.list.root).toBeVisible();
    await page.goBack();
    await expect(shell.home).toBeVisible();
    await page.goBack();
    await expect(page).toHaveURL(OUTSIDE);
  });

  test('a Chat address typed into a page already open lies on that page, Back from it showing the page that was open', async ({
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
  test('a reply that lands while the list shows marks its row and the tab; one that ends while a view shows marks nothing in sight until the list shows again', async ({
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
