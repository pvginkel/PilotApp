/**
 * The addresses that Chat and the dashboard had once, a hash behind the app's path (F160.3, F175.2): a link to one that
 * was handed out, and one typed into the open page, lead where they led, and the address bar has the screen's own
 * address in the place of the old one. What each form is for the other is src/lib/app-history.test.ts's; here is what
 * the browser does with one, and that the Projects screen behind is never drawn anew.
 */

import type { Locator, Page } from '@playwright/test';
import type { Controller } from '../support/controller';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { dashboardAddress } from '../support/page-objects/dashboard-page';
import { projectAddress } from '../support/projects';
import { text } from '../chat/chat-tab/support';

const PHONE = { width: 390, height: 844 };
/** A page of no app's, from which a link is followed. */
const OUTSIDE = '/manifest.json';
const BY_PROJECT = 't=qw&by=project&m=cost.sum&col=none';
const BY_MODEL = 't=qw&by=model&m=cost.sum&col=none';

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** Types `hash` behind the address that the open page is at, a new entry. */
const typeHash = (page: Page, hash: string) => page.evaluate((typed) => (location.hash = typed), hash);

/** The party's reply in the session's turn: its words, then the turn's end. */
async function reply(controller: Controller, envId: string, session: string, words: string): Promise<void> {
  await controller.play(envId, session, [text(makeUnique('reply'), words)]);
  await controller.finish(envId, session, 'success', words);
}

/** Marks what is drawn in `root`, which one drawn anew doesn't have. */
const mark = (root: Locator) => root.evaluate((element) => void (element.dataset.marked = 'yes'));

test.describe('An address that Chat or the dashboard had once', () => {
  test('opened from a link, behind the bare address or a project’s, leads to the same chat or view, its new address in its place in the history and the project behind it; each screen’s tab leads to its own, and a reload keeps all of it', { tag: ['@core', '@flow'] }, async ({
    page,
    people,
    projects,
    controller,
    chats,
    shell,
    timeline,
    dashboard,
    chatScreen,
    standaloneChats,
  }) => {
    const me = await people.signIn();
    const behind = await projects.make({ name: makeUnique('Behind'), members: [me.handle!] });
    const last = await projects.make({ name: makeUnique('Last'), members: [me.handle!] });
    const { chat, session } = await standaloneChats.pilot(makeUnique('Which lake?'));
    await reply(controller, chats.store, session, 'The blue one.');
    await timeline.open(last);

    for (const [address, project] of [
      ['/', last],
      [projectAddress(behind), behind],
    ]) {
      await page.goto(OUTSIDE);
      const entries = await historyLength(page);
      await page.goto(`${address}#chat/${chat.id}`);
      await expect(chatScreen.chat.texts).toHaveText(['The blue one.']);
      await expect(page).toHaveURL(`/projects/chat/${chat.id}`);
      await expect(shell.projectsTab).toHaveAttribute('href', projectAddress(project));
      await expect(shell.chatTab).toHaveAttribute('href', '/projects/chat');
      await expect(shell.dashboardTab).toHaveAttribute('href', '/projects/dashboard');

      await page.goto(`${address}#dash/${BY_PROJECT}`);
      await expect(dashboard.byHeading).toHaveText('Project');
      const [tab] = await dashboard.keptTabs();
      await expect(page).toHaveURL(dashboardAddress(BY_PROJECT, tab.id));
      await expect(shell.projectsTab).toHaveAttribute('href', projectAddress(project));
      await expect(shell.dashboardTab).toHaveAttribute('href', dashboardAddress(BY_PROJECT, tab.id));
      expect(await historyLength(page)).toBe(entries + 2);

      await page.reload();
      await expect(dashboard.byHeading).toHaveText('Project');
      await expect(page).toHaveURL(dashboardAddress(BY_PROJECT, tab.id));
      await shell.projectsTab.click();
      await expect(page).toHaveURL(projectAddress(project));
      await expect(timeline.root).toBeVisible();

      // Back to the view and to the chat, each by its new address.
      await page.goBack();
      await expect(dashboard.byHeading).toHaveText('Project');
      await page.goBack();
      await expect(page).toHaveURL(`/projects/chat/${chat.id}`);
      await expect(chatScreen.chat.texts).toHaveText(['The blue one.']);
    }
  });

  test('typed into the open page, at a project’s address or while it is at Chat’s or the dashboard’s, leads there as one entry more, the project behind left as it was', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    controller,
    chats,
    shell,
    timeline,
    dashboard,
    chatScreen,
    standaloneChats,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Open'), members: [me.handle!] });
    const { chat, session } = await standaloneChats.pilot(makeUnique('Which lake?'));
    await reply(controller, chats.store, session, 'The blue one.');
    await timeline.open(project);
    await mark(timeline.root);
    const entries = await historyLength(page);

    await typeHash(page, `#chat/${chat.id}`);
    await expect(chatScreen.chat.texts).toHaveText(['The blue one.']);
    await expect(page).toHaveURL(`/projects/chat/${chat.id}`);
    expect(await historyLength(page)).toBe(entries + 1);

    // At Chat's address, the dashboard's, then a view of its own there, then Chat's again.
    await typeHash(page, `#dash/one/${BY_PROJECT}`);
    await expect(dashboard.byHeading).toHaveText('Project');
    await expect(page).toHaveURL(dashboardAddress(BY_PROJECT, 'one'));
    await typeHash(page, `#two/${BY_MODEL}`);
    await expect(dashboard.byHeading).toHaveText('Model');
    await expect(page).toHaveURL(dashboardAddress(BY_MODEL, 'two'));
    await typeHash(page, '#chat/new');
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(page).toHaveURL('/projects/chat/new');
    expect(await historyLength(page)).toBe(entries + 4);

    await page.goBack();
    await expect(dashboard.byHeading).toHaveText('Model');
    await expect(page).toHaveURL(dashboardAddress(BY_MODEL, 'two'));
    await page.goBack();
    await page.goBack();
    await expect(chatScreen.chat.texts).toHaveText(['The blue one.']);
    await expect(page).toHaveURL(`/projects/chat/${chat.id}`);
    await page.goBack();
    await expect(page).toHaveURL(projectAddress(project));
    await expect(timeline.root).toBeVisible();
    await expect(timeline.root).toHaveAttribute('data-marked', 'yes');

    await page.goForward();
    await expect(page).toHaveURL(`/projects/chat/${chat.id}`);
    await shell.projectsTab.click();
    await expect(page).toHaveURL(projectAddress(project));
    await expect(timeline.root).toHaveAttribute('data-marked', 'yes');
  });
});

test.describe('On a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('an address that a chat had once lies on the home where it was opened from a link, and on the page that was open where it was typed there', { tag: '@flow' }, async ({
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
    const project = await projects.make({ name: makeUnique('Phone'), members: [me.handle!] });
    const { chat, session } = await standaloneChats.pilot(makeUnique('Which lake?'));
    await reply(controller, chats.store, session, 'The blue one.');

    await page.goto(OUTSIDE);
    await page.goto(`${projectAddress(project)}#chat/${chat.id}`);
    await expect(chatScreen.chat.texts).toHaveText(['The blue one.']);
    await expect(page).toHaveURL(`/projects/chat/${chat.id}`);
    await page.goBack();
    await expect(page).toHaveURL('/projects');
    await expect(shell.home).toBeVisible();
    await page.goBack();
    await expect(page).toHaveURL(OUTSIDE);

    await timeline.open(project);
    await expect(timeline.root).toBeVisible();
    await typeHash(page, `#chat/${chat.id}`);
    await expect(chatScreen.chat.texts).toHaveText(['The blue one.']);
    await expect(page).toHaveURL(`/projects/chat/${chat.id}`);
    await page.goBack();
    await expect(page).toHaveURL(projectAddress(project));
    await expect(timeline.root).toBeVisible();
  });
});
