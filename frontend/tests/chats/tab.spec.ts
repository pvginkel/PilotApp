/**
 * Chat's tab in the top bar off a phone (F175.1, F175.2, F175.4), against chats made through Chat's
 * own routes, their replies played on the fake: a press shows Chat as one new entry, where `#chat/`
 * enters, and Back shows the screen before; with a key held, or with the middle button, the
 * browser opens its address as a link, the page staying as it is. Its dot, white on the bar's blue
 * on the icon's corner with no count, stands while any chat holds a reply the person has not seen:
 * from the page's load, Chat never drawn for it; the same on every device of the person's, gone on
 * each at once as the chat is seen on one, and each person's own; never for a reply watched as it
 * lands; as last known while the page's stream is down, caught up as it comes back; and apart from
 * the project chat's dot both ways, with no push.
 *
 * The worker's backend holds every chat its earlier specs made, everyone's; a chat's reply marks it
 * only for its people, so a spec's fresh person sees the dot for its own chats alone.
 */

import type { Locator, Page } from '@playwright/test';
import type { Controller } from '../support/controller';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitForUiState } from '../support/helpers';
import { createDeploymentSseHelper } from '../support/helpers/deployment-sse';
import { ShellPage } from '../support/page-objects/shell-page';
import { projectAddress } from '../support/projects';
import { text } from '../chat/chat-tab/support';

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The box of `locator`, in the window's pixels. */
const box = async (locator: Locator) => (await locator.boundingBox())!;

/** A page of the same person's beside the spec's, open at the app's bare address with its stream up. */
async function anotherDevice(page: Page): Promise<{ device: Page; shell: ShellPage }> {
  const device = await page.context().newPage();
  const shell = new ShellPage(device);
  await device.goto('/');
  await expect(shell.chatTab).toBeVisible();
  await createDeploymentSseHelper(device).ensureConnected();
  return { device, shell };
}

/** The party's reply in the session's turn: its words, then the turn's end. */
async function reply(controller: Controller, envId: string, session: string, words: string): Promise<void> {
  await controller.play(envId, session, [text(makeUnique('reply'), words)]);
  await controller.finish(envId, session, 'success', words);
}

/** Whether Chat's tab's dot showed at any moment since `watchDot()`. */
async function watchDot(page: Page): Promise<() => Promise<boolean>> {
  await page.evaluate(() => {
    const found = { dot: false };
    (window as unknown as { tabDotFound: typeof found }).tabDotFound = found;
    const look = () => {
      if (document.querySelector('[data-testid="shell.screens.chat.unread"]') !== null) found.dot = true;
    };
    new MutationObserver(look).observe(document.body, { subtree: true, childList: true });
  });
  return () => page.evaluate(() => (window as unknown as { tabDotFound: { dot: boolean } }).tabDotFound.dot);
}

test.describe("Chat's tab", () => {
  test('a press shows Chat as one new entry, where `#chat/` enters, and Back shows the screen before; a press with a key held or the middle button opens its address as a link', { tag: '@core' }, async ({
    page,
    people,
    projects,
    shell,
    timeline,
    chatScreen,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Tab'), members: [me.handle!] });
    await timeline.open(project);
    await expect(chatScreen.root).toHaveCount(0);
    const entries = await historyLength(page);

    await shell.chatTab.click();
    await expect(chatScreen.root).toBeVisible();
    await expect(page).toHaveURL(`${projectAddress(project)}#chat/new`);
    expect(await historyLength(page)).toBe(entries + 1);
    await expect(shell.chatTab).toHaveAttribute('aria-current', 'page');
    await expect(shell.projectsTab).not.toHaveAttribute('aria-current');
    await expect(shell.app).toBeHidden();
    // A press on the tab showing does nothing.
    await shell.chatTab.click();
    expect(await historyLength(page)).toBe(entries + 1);

    await page.goBack();
    await expect(page).toHaveURL(projectAddress(project));
    await expect(shell.app).toBeVisible();
    await expect(chatScreen.root).toBeHidden();
    await expect(shell.projectsTab).toHaveAttribute('aria-current', 'page');

    // The browser's own: its address opened where the browser opens a link, this page as it was.
    for (const press of [{ modifiers: ['ControlOrMeta' as const] }, { button: 'middle' as const }]) {
      const opened = page.context().waitForEvent('page');
      await shell.chatTab.click(press);
      const other = await opened;
      await expect(other).toHaveURL(new RegExp(`^[^#]*${projectAddress(project)}#chat/`));
      await other.close();
      await expect(page).toHaveURL(projectAddress(project));
      expect(await historyLength(page)).toBe(entries + 1);
      await expect(shell.app).toBeVisible();
    }
  });
});

test.describe("Chat's tab's dot", () => {
  test('stands from the page’s load while a chat holds a reply the person has not seen, Chat never drawn for it: white on the bar’s blue at the icon’s corner, no count; gone once the chat is seen', async ({
    people,
    controller,
    chats,
    shell,
    chatScreen,
    standaloneChats,
  }) => {
    await people.signIn();
    const { chat, session } = await standaloneChats.pilot(makeUnique('Is the stove packed?'));
    await reply(controller, chats.store, session, 'It is.');
    await expect.poll(async () => (await standaloneChats.get(chat.id)).unread).toBe(true);

    await shell.open('/');
    await expect(shell.chatDot).toBeVisible();
    await expect(chatScreen.root).toHaveCount(0);
    await expect(shell.chatDot).toHaveText('');
    await expect(shell.chatTab).toHaveAccessibleName('Chat');
    await expect(shell.chatDot).toHaveCSS('background-color', 'rgb(255, 255, 255)');
    const ring = await shell.topBar.evaluate((bar) => getComputedStyle(bar).backgroundColor);
    await expect(shell.chatDot).toHaveCSS('box-shadow', `${ring} 0px 0px 0px 2px`);
    const [dot, icon] = [await box(shell.chatDot), await box(shell.chatTab.locator('svg'))];
    expect([dot.width, dot.height]).toEqual([8, 8]);
    expect(dot.x + dot.width).toBeCloseTo(icon.x + icon.width + 3, 0);
    expect(dot.y).toBeCloseTo(icon.y - 1, 0);

    // Chat shown on a new chat, the chat unseen still: the dot stands.
    await shell.chatTab.click();
    await expect(chatScreen.root).toBeVisible();
    await expect(shell.chatDot).toBeVisible();

    // Seen at its end, the dot goes.
    const seen = chatScreen.chat.acted('read');
    await chatScreen.list.row(chat.id).click();
    await seen;
    await expect(shell.chatDot).toHaveCount(0);
  });

  test('is the same on every device of the person’s, gone on each at once as the chat is seen on one; each person’s own; a reply watched as it lands puts none', async ({
    page,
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
    const seen = chatScreen.chat.acted('read');
    await chatScreen.open();
    await deploymentSse.ensureConnected();
    await chatScreen.list.row(chat.id).click();
    await seen;
    await expect(shell.chatDot).toHaveCount(0);
    const { device, shell: there } = await anotherDevice(page);
    await expect(there.chatDot).toHaveCount(0);

    // Another person's chat and its reply: not theirs, so no dot.
    const bea = await chats.other('Bea Example', makeUnique('bea', 8));
    const theirs = await standaloneChats.pilot(makeUnique('Where is the map?'), bea);
    await reply(controller, chats.store, theirs.session, 'In the tent.');
    await expect(chatScreen.list.row(theirs.chat.id)).toBeVisible();
    await expect(shell.chatDot).toHaveCount(0);
    await expect(there.chatDot).toHaveCount(0);

    // A reply in the person's chat while it is not shown: the dot on both devices.
    await shell.projectsTab.click();
    await standaloneChats.send(chat.id, 'And the boat?');
    await chats.working(session);
    await reply(controller, chats.store, session, 'The red one.');
    await expect(shell.chatDot).toBeVisible();
    await expect(there.chatDot).toBeVisible();

    // Seen here, gone here and, with no read of its own, there.
    const marked = chatScreen.chat.acted('read');
    await shell.chatTab.click();
    await marked;
    await expect(shell.chatDot).toHaveCount(0);
    await expect(there.chatDot).toHaveCount(0);
    await device.close();

    // A reply watched as it lands: the tab never shows the dot.
    await standaloneChats.send(chat.id, 'And the oars?');
    await expect(chatScreen.chat.stop).toBeVisible();
    await chats.working(session);
    const dotShown = await watchDot(page);
    const watched = chatScreen.chat.acted('read');
    const read = waitForUiState(page, 'shell.chat-dot', 'ready');
    await reply(controller, chats.store, session, 'Two oars.');
    await watched;
    await read;
    await expect(chatScreen.chat.texts.last()).toHaveText('Two oars.');
    expect((await standaloneChats.get(chat.id)).unread).toBe(false);
    await expect(shell.chatDot).toHaveCount(0);
    expect(await dotShown()).toBe(false);
  });

  test('stands as last known while the page’s stream is down, and catches up as it comes back', async ({
    people,
    controller,
    chats,
    shell,
    standaloneChats,
    deploymentSse,
    outage,
  }) => {
    await people.signIn();
    const { chat, session } = await standaloneChats.pilot(makeUnique('Is the stove packed?'));
    await reply(controller, chats.store, session, 'It is.');
    await shell.open('/');
    await deploymentSse.ensureConnected();
    await expect(shell.chatDot).toBeVisible();

    // Down, the page keeps its dot while the chat is seen on another device of the person's.
    await outage.drop();
    await expect(shell.connection).toBeVisible();
    expect((await deploymentSse.getStatus()).isConnected).toBe(false);
    await standaloneChats.read(chat.id);
    expect((await standaloneChats.get(chat.id)).unread).toBe(false);
    await expect(shell.chatDot).toBeVisible();

    // Back up, it reads again: gone.
    await outage.end();
    await deploymentSse.connect();
    await expect(shell.chatDot).toHaveCount(0);
  });

  test('is apart from the project chat’s dot both ways: a Chat reply marks no project, and a project’s reply, while Chat shows, marks its chat and not Chat’s tab; neither sends a push', async ({
    people,
    projects,
    controller,
    chats,
    shell,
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
    await shell.open('/profile');
    await shell.listening();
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
    await expect(shell.chatDot).toBeVisible();
    await expect(chat.tabDot).toHaveCount(0);
    await expect.poll(async () => (await chats.list(project)).unread).toBe(false);
    await chat.tab.click();

    // Chat shows, its chat seen: no dot.
    const seen = chatScreen.chat.acted('read');
    await shell.chatTab.click();
    await chatScreen.list.row(mine.chat.id).click();
    await seen;
    await expect(shell.chatDot).toHaveCount(0);

    // A project's reply while Chat shows: the Projects screen behind it shows no project, so the
    // reply marks its chat, and Chat's tab has no dot.
    await chats.send(project, 'And the tent?');
    await chats.working(projectSession);
    await reply(controller, chats.store, projectSession, 'The dome.');
    await expect(chat.tabDot).toHaveCount(1);
    await expect.poll(async () => (await chats.list(project)).unread).toBe(true);
    await expect(shell.chatDot).toHaveCount(0);

    // Projects shows the project's chat at its end: seen there.
    const shown = chat.acted('read');
    await shell.projectsTab.click();
    await shown;
    await expect(chat.tabDot).toHaveCount(0);
    expect(await browserPush.pushes()).toEqual([]);
  });
});
