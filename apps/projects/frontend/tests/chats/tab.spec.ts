/**
 * Chat's entry in the shell's top bar off a phone (F175.1, F175.2, F175.4), against chats made through Chat's
 * own routes, their replies played on the fake: a press shows Chat as one new entry of the history, where
 * `/projects/chat` enters, and Back shows the screen before; with a key held, or with the middle button, the
 * browser opens its address as a link, the page staying as it is. Its dot, by the badge that the app's backend
 * has Core keep, stands while any chat holds a reply the person has not seen: from the page's load, Chat never
 * drawn for it; the same on every device of the person's, gone on each as the chat is seen on one, and each
 * person's own; never for a reply watched as it lands; and apart from the project chat's dot both ways, with no
 * push. How the dot looks, and that it is right again once a stream that broke is back, are Core's own suites'.
 *
 * The worker's backend holds every chat its earlier specs made, everyone's; a chat's reply marks it
 * only for its people, so a spec's fresh person sees the dot for its own chats alone.
 */

import type { Page } from '@playwright/test';
import type { Controller } from '../support/controller';
import { test, expect } from '../support/fixtures';
import { topPage } from '../support/framed-page';
import { makeUnique } from '../support/helpers';
import { historyLength } from '../support/history';
import { AroundPage } from '../support/page-objects/around-page';
import { projectAddress } from '../support/projects';
import { text } from '../chat/chat-tab/support';

/** A page of the same person's beside the spec's, open at the app's bare address. */
async function anotherDevice(page: Page): Promise<{ device: Page; around: AroundPage }> {
  const device = await page.context().newPage();
  const around = new AroundPage(device);
  await device.goto('/');
  await expect(around.chatEntry).toBeVisible();
  return { device, around };
}

/** The party's reply in the session's turn: its words, then the turn's end. */
async function reply(controller: Controller, envId: string, session: string, words: string): Promise<void> {
  await controller.play(envId, session, [text(makeUnique('reply'), words)]);
  await controller.finish(envId, session, 'success', words);
}

/** How often the dot on Chat's entry has come since `watchDot()`, before which there is none. */
async function watchDot(appPage: Page): Promise<() => Promise<number>> {
  const page = topPage(appPage);
  await page.evaluate(() => {
    const watched = { stands: false, came: 0 };
    (window as unknown as { dotWatched: typeof watched }).dotWatched = watched;
    const look = () => {
      const stands = document.querySelector('[data-testid="shell.entries.unread"]') !== null;
      if (stands && !watched.stands) watched.came += 1;
      watched.stands = stands;
    };
    new MutationObserver(look).observe(document.body, { subtree: true, childList: true });
  });
  return () => page.evaluate(() => (window as unknown as { dotWatched: { came: number } }).dotWatched.came);
}

test.describe("Chat's entry", () => {
  test('a press shows Chat as one new entry, where `/projects/chat` enters, and Back shows the screen before; a press with a key held or the middle button opens its address as a link', { tag: ['@core', '@flow'] }, async ({
    page,
    people,
    projects,
    shell,
    around,
    timeline,
    chatScreen,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Tab'), members: [me.handle!] });
    await timeline.open(project);
    await expect(chatScreen.root).toHaveCount(0);
    const entries = await historyLength(page);

    await around.chatEntry.click();
    await expect(chatScreen.root).toBeVisible();
    await expect(page).toHaveURL('/projects/chat/new');
    expect(await historyLength(page)).toBe(entries + 1);
    await expect(around.chatEntry).toHaveAttribute('aria-current', 'page');
    await expect(around.projectsEntry).not.toHaveAttribute('aria-current');
    await expect(shell.app).toBeHidden();
    // A press on the entry showing does nothing.
    await around.chatEntry.click();
    expect(await historyLength(page)).toBe(entries + 1);

    await page.goBack();
    await expect(page).toHaveURL(projectAddress(project));
    await expect(shell.app).toBeVisible();
    await expect(chatScreen.root).toBeHidden();
    await expect(around.projectsEntry).toHaveAttribute('aria-current', 'page');

    // The browser's own: its address opened where the browser opens a link, this page as it was.
    for (const press of [{ modifiers: ['ControlOrMeta' as const] }, { button: 'middle' as const }]) {
      const opened = page.context().waitForEvent('page');
      await around.chatEntry.click(press);
      const other = await opened;
      await expect(other).toHaveURL('/projects/chat/new');
      await other.close();
      await expect(page).toHaveURL(projectAddress(project));
      expect(await historyLength(page)).toBe(entries + 1);
      await expect(shell.app).toBeVisible();
    }
  });
});

test.describe("The dot on Chat's entry", () => {
  test('is the same on every device of the person’s, gone on each at once as the chat is seen on one; each person’s own; a reply watched as it lands puts none', { tag: '@live' }, async ({
    page,
    people,
    controller,
    chats,
    around,
    chatScreen,
    standaloneChats,
    deploymentSse,
  }) => {
    await people.signIn();
    const { chat, session } = await standaloneChats.pilot(makeUnique('Which lake?'));
    await reply(controller, chats.store, session, 'The blue one.');
    await chatScreen.open();
    await deploymentSse.ensureConnected();
    await chatScreen.list.row(chat.id).click();
    // Its mark's answer, come since the press or still to come: the wait's time holds nothing of the page's load.
    await chatScreen.chat.acted('read');
    await expect(around.chatDot).toHaveCount(0);
    const { device, around: there } = await anotherDevice(page);
    await expect(there.chatDot).toHaveCount(0);

    // Another person's chat and its reply: not theirs, so no dot.
    const bea = await chats.other('Bea Example', makeUnique('bea', 8));
    const theirs = await standaloneChats.pilot(makeUnique('Where is the map?'), bea);
    await reply(controller, chats.store, theirs.session, 'In the tent.');
    await expect(chatScreen.list.row(theirs.chat.id)).toBeVisible();
    await expect(around.chatDot).toHaveCount(0);
    await expect(there.chatDot).toHaveCount(0);

    // A reply in the person's chat while it is not shown: the dot on both devices.
    await around.projectsEntry.click();
    await standaloneChats.send(chat.id, 'And the boat?');
    await chats.working(session);
    await reply(controller, chats.store, session, 'The red one.');
    await expect(around.chatDot).toBeVisible();
    await expect(there.chatDot).toBeVisible();

    // Seen here, gone here and, with no read of its own, there.
    const marked = chatScreen.chat.acted('read');
    await around.chatEntry.click();
    await marked;
    await expect(chatScreen.chat.texts.last()).toHaveText('The red one.');
    await expect(around.chatDot).toHaveCount(0);
    await expect(there.chatDot).toHaveCount(0);
    await device.close();

    // A reply watched as it lands brings no dot: the one of a reply after it, in a chat that is not shown, is the first
    // since.
    const unseen = await standaloneChats.pilot(makeUnique('And the map?'));
    await standaloneChats.send(chat.id, 'And the oars?');
    await expect(chatScreen.chat.stop).toBeVisible();
    await chats.working(session);
    const came = await watchDot(page);
    const watched = chatScreen.chat.acted('read');
    await reply(controller, chats.store, session, 'Two oars.');
    await watched;
    await expect(chatScreen.chat.texts.last()).toHaveText('Two oars.');
    expect((await standaloneChats.get(chat.id)).unread).toBe(false);
    await reply(controller, chats.store, unseen.session, 'In the tent.');
    await expect(around.chatDot).toBeVisible();
    expect(await came()).toBe(1);
  });

  test('is apart from the project chat’s dot both ways: a Chat reply marks no project, and a project’s reply, while Chat shows, marks its chat and not Chat’s entry; neither sends a push', { tag: '@live' }, async ({
    people,
    projects,
    controller,
    chats,
    around,
    profile,
    timeline,
    panel,
    chat,
    chatScreen,
    standaloneChats,
    deploymentSse,
    browserPush,
  }) => {
    await browserPush.install();
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Apart'), members: [me.handle!] });
    await profile.open();
    await profile.turnDevice();
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    await expect(chat.tab).toHaveAttribute('aria-selected', 'true');
    const { session: projectSession } = await chats.start(project, 'Plan the route.');
    const projectSeen = chat.acted('read');
    await reply(controller, chats.store, projectSession, 'By the lake.');
    await projectSeen;
    await expect(chat.tabDot).toHaveCount(0);

    // A Chat reply, the project's chat out of view on the Documents tab, where its dot would show:
    // Chat's dot, and none on the project's chat, which stays seen.
    await panel.documentsTab.click();
    const mine = await standaloneChats.pilot(makeUnique('Is the stove packed?'));
    await reply(controller, chats.store, mine.session, 'It is.');
    await expect(around.chatDot).toBeVisible();
    await expect(chat.tabDot).toHaveCount(0);
    await expect.poll(async () => (await chats.list(project)).unread).toBe(false);
    await chat.tab.click();

    // Chat shows on a new chat, the chat unseen still: the dot stands. The chat seen: no dot.
    await around.chatEntry.click();
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(around.chatDot).toBeVisible();
    await chatScreen.list.row(mine.chat.id).click();
    await chatScreen.chat.acted('read');
    await expect(around.chatDot).toHaveCount(0);

    // A project's reply while Chat shows: the Projects screen behind it shows no project, so the
    // reply marks its chat, and Chat's entry has no dot.
    await chats.send(project, 'And the tent?');
    await chats.working(projectSession);
    await reply(controller, chats.store, projectSession, 'The dome.');
    await expect(chat.tabDot).toHaveCount(1);
    await expect.poll(async () => (await chats.list(project)).unread).toBe(true);
    await expect(around.chatDot).toHaveCount(0);

    // Projects shows the project's chat at its end: seen there.
    const shown = chat.acted('read');
    await around.projectsEntry.click();
    await shown;
    await expect(chat.tabDot).toHaveCount(0);
    expect(await browserPush.pushes()).toEqual([]);
  });
});
