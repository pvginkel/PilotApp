/**
 * The app in a frame that the shell really hides, which a person brings about by going to the shell's profile page and
 * back (F160.5): each screen is found as it was left, what came meanwhile in it, and nothing of it is loaded again. Nothing
 * counts as seen meanwhile: a reply that came stays unread, and the dashboard reads no figure. That nobody is at a project
 * there is beat.spec.ts's. What holds what is read in its place, and which of two landings wins, have their tests on a page
 * that is hidden whole, src/components/timeline/timeline-hidden.browser.test.tsx and timeline-landing.browser.test.tsx,
 * and when a screen is in view src/components/shell/desk-frame.browser.test.tsx and those beside it.
 */

import type { Locator, Page } from '@playwright/test';
import { COLLECTION } from '@/lib/channel-names';
import { text } from '../chat/chat-tab/support';
import { askOf } from '../support/ask';
import type { Controller } from '../support/controller';
import { TALLY } from '../support/collection';
import { test, expect } from '../support/fixtures';
import { topPage } from '../support/framed-page';
import { makeUnique } from '../support/helpers';
import { waitForSseEvent } from '../support/helpers/test-events';
import { ITEM_MARGIN } from '../support/landing';
import { holdAnswers } from '../support/network';
import { AroundPage } from '../support/page-objects/around-page';
import { addressOf } from '../support/page-objects/timeline-page';
import { dashboardAddress } from '../support/page-objects/dashboard-page';
import { ProfilePage } from '../support/page-objects/profile-page';
import { projectAddress } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

const PHONE = { width: 390, height: 844 };

const paragraphs = (of: string, count: number) => `${Array.from({ length: count }, (_, index) => `${of}, part ${index + 1}.`).join('\n\n')}\n`;
/** A reply longer than the chat's view. */
const LONG = paragraphs('By the lake', 40);

const frameOf = (page: Page) => topPage(page).getByTestId('shell.frame.projects');

/** Goes to the profile page by the avatar's menu: the app's frame is hidden. */
async function away(page: Page): Promise<void> {
  const around = new AroundPage(page);
  await around.user.click();
  await around.profileItem.click();
  await isAway(page);
}

async function isAway(page: Page): Promise<void> {
  await expect(new ProfilePage(page).root).toBeVisible();
  await expect(frameOf(page)).toBeHidden();
}

/** Goes back to the app: its frame is shown. */
async function back(page: Page): Promise<void> {
  await page.goBack();
  await expect(frameOf(page)).toBeVisible();
}

/** Marks what is drawn in `root`, which one drawn anew doesn't have. */
const mark = (root: Locator) => root.evaluate((element) => void (element.dataset.marked = 'yes'));
const isMarked = (root: Locator) => expect(root).toHaveAttribute('data-marked', 'yes');

/** How far `box` is scrolled down, in whole pixels. */
const placeOf = (box: Locator) => box.evaluate(({ scrollTop }) => Math.round(scrollTop));

/** How often a document was loaded, in the tab or in the frame, from here on. */
function loads(page: Page): () => number {
  let counted = 0;
  page.on('request', (request) => {
    if (request.isNavigationRequest()) counted += 1;
  });
  return () => counted;
}

/** The party's reply in the session's turn. */
async function reply(controller: Controller, envId: string, session: string, words: string): Promise<void> {
  await controller.play(envId, session, [text(makeUnique('reply'), words)]);
  await controller.finish(envId, session, 'success', words);
}

test('a timeline left half-way has the item being read where it stood, though one above it grew meanwhile, and nothing is loaded again', { tag: ['@core', '@flow'] }, async ({
  page,
  people,
  projects,
  timeline,
  hearing,
}) => {
  const me = await people.signIn();
  const id = await projects.makeWithSession({ name: makeUnique('Half-way'), members: [me.handle!] });
  const items: string[] = [];
  for (const title of ['Alpha', 'Bravo', 'Charlie', 'Delta', 'Echo', 'Foxtrot']) items.push(await projects.place(id, { kind: 'notice', title, text: paragraphs(title, 8) }));
  await timeline.open(id);
  await hearing.settled();
  const [above, read] = [timeline.item(items[0]!), timeline.item(items[3]!)];
  // Its head some way under the timeline's top, the item above it in sight still.
  await timeline.root.evaluate((feed, item) => feed.scrollBy({ top: item!.getBoundingClientRect().top - feed.getBoundingClientRect().top - 120 }), await read.root.elementHandle());
  await expect.poll(() => timeline.topOf(read.root)).toBe(120);
  const scrolled = await timeline.scrollTop();
  await mark(timeline.root);
  const loaded = loads(page);

  await away(page);
  await projects.save(items[0]!, `---\ntitle: Alpha\n---\n\n${paragraphs('Alpha anew', 20)}`);
  await expect(above.text).toContainText('Alpha anew, part 20.');
  await back(page);

  await expect.poll(() => timeline.topOf(read.root)).toBe(120);
  expect(await timeline.scrollTop()).toBeGreaterThan(scrolled + 100);
  await isMarked(timeline.root);
  expect(loaded()).toBe(0);
});

test('a tap on a notification that shows the app again leads to its own item, and not to the one that the hidden page was still on its way to', { tag: '@flow' }, async ({
  page,
  people,
  projects,
  timeline,
}) => {
  const me = await people.signIn();
  const id = await projects.makeWithSession({ name: makeUnique('Two links'), members: [me.handle!] });
  const items: string[] = [];
  for (const title of ['Alpha', 'Bravo', 'Charlie', 'Delta', 'Echo', 'Foxtrot', 'Golf', 'Hotel']) {
    items.push(await projects.place(id, { kind: 'notice', title, text: paragraphs(title, 8) }));
  }
  const [first, last] = [items[1]!, items[5]!];
  // The timeline comes while the page is hidden, which can go to the item only once it is shown, and has no width then
  // until the side panel, drawn in the same moment, has its own.
  const land = await holdAnswers(page, '/api/projects/ui/projects/*/timeline');
  await page.goto(addressOf(id, first));
  await away(page);
  await land();
  await expect(timeline.item(last).root).toBeAttached();

  await topPage(page).evaluate((goTo) => {
    const { port1 } = new MessageChannel();
    navigator.serviceWorker.dispatchEvent(new MessageEvent('message', { data: { goTo }, ports: [port1] }));
  }, addressOf(id, last));

  await expect(frameOf(page)).toBeVisible();
  await expect(timeline.item(last).root).toHaveClass(/\bflash\b/);
  await expect.poll(() => timeline.topOf(timeline.item(last).root)).toBe(ITEM_MARGIN);
  await expect(timeline.item(first).root).not.toBeInViewport();
});

test('a chat left scrolled up is found there, its reply that came meanwhile unread until its end shows; one left at its end follows a reply, which is unread until the person is back', { tag: '@live' }, async ({
  page,
  people,
  controller,
  chats,
  around,
  chatScreen,
  standaloneChats,
  hearing,
}) => {
  await people.signIn();
  const { chat, session } = await standaloneChats.pilot(makeUnique('Which lake?'));
  await reply(controller, chats.store, session, LONG);
  await chatScreen.open();
  await hearing.settled();
  const { body, texts } = chatScreen.chat;
  const seen = chatScreen.chat.acted('read');
  await chatScreen.list.row(chat.id).click();
  await seen;
  await mark(body);
  const unread = async () => (await standaloneChats.get(chat.id)).unread;
  const fromEnd = () => body.evaluate((view) => view.scrollHeight - view.scrollTop - view.clientHeight);

  // At its end.
  await expect.poll(fromEnd).toBeLessThan(2);
  await away(page);
  await standaloneChats.send(chat.id, 'And the boat?');
  await chats.working(session);
  await reply(controller, chats.store, session, 'The red one.');
  await expect(texts.last()).toHaveText('The red one.');
  await expect(around.chatDot).toBeVisible();
  expect(await unread()).toBe(true);
  const marked = chatScreen.chat.acted('read');
  await back(page);
  await marked;
  await expect(around.chatDot).toHaveCount(0);
  await expect.poll(fromEnd).toBeLessThan(2);

  // Scrolled up.
  const up = chatScreen.chat.sticky(false);
  await body.hover();
  await page.mouse.wheel(0, -600);
  await up;
  await expect.poll(fromEnd).toBeGreaterThan(300);
  const left = await placeOf(body);
  await away(page);
  await standaloneChats.send(chat.id, 'And the oars?');
  await chats.working(session);
  await reply(controller, chats.store, session, 'Two oars.');
  await expect(around.chatDot).toBeVisible();
  await back(page);
  expect(await placeOf(body)).toBe(left);
  await expect(around.chatDot).toBeVisible();
  expect(await unread()).toBe(true);
  const markedAgain = chatScreen.chat.acted('read');
  await body.evaluate((view) => view.scrollTo({ top: view.scrollHeight }));
  await markedAgain;
  await expect(around.chatDot).toHaveCount(0);
  await isMarked(body);
});

test('a reply in a project’s chat that comes while the app is hidden is unread until the person is back', { tag: '@live' }, async ({
  page,
  people,
  projects,
  controller,
  chats,
  timeline,
  chat,
  hearing,
}) => {
  const me = await people.signIn();
  const project = await projects.make({ name: makeUnique('Unseen'), members: [me.handle!] });
  await timeline.open(project);
  await hearing.settled();
  const { session } = await chats.start(project, 'Plan the route.');
  await away(page);
  await reply(controller, chats.store, session, 'By the lake.');
  await expect(chat.texts.last()).toHaveText('By the lake.');
  await expect(chat.tabDot).toHaveCount(1);
  expect((await chats.list(project)).unread).toBe(true);

  const marked = chat.acted('read');
  await back(page);
  await marked;
  await expect(chat.tabDot).toHaveCount(0);
});

test('the dashboard’s table and its charts are found as they were left; a walk’s figures are read as the page is shown, and not before', { tag: '@flow' }, async ({
  page,
  people,
  projects,
  collection,
  shell,
  dashboard,
  hearing,
}) => {
  await setDesktopViewport(page, { width: 1280, height: 620 });
  const me = await people.signIn();
  const ids: string[] = [];
  for (const name of ['Recipes', 'Bikes', 'Pantry', 'Rides']) ids.push(await projects.make({ name: makeUnique(name), members: [me.handle!] }));
  await collection.loadScenario('tally', { 'recipe-box': ids[0], 'bike-log': ids[1] });
  const chip = `c=project:${[...ids].sort().join(',')}`;
  await shell.open(dashboardAddress(`t=all&by=call&p=table&m=cost.sum&m=tokens.sum&${chip}&col=none`));
  await hearing.settled(COLLECTION);
  await expect(dashboard.tableRows).toHaveCount(TALLY.calls);
  await dashboard.table.evaluate((table) => table.scrollTo({ top: 120 }));
  await expect.poll(async () => (await dashboard.tableScroll()).top).toBe(120);
  await mark(dashboard.table);
  const reads = dashboard.dashboardReads();

  await away(page);
  await back(page);
  await isMarked(dashboard.table);
  expect(await dashboard.tableScroll()).toEqual({ top: 120, left: 0 });
  expect(reads()).toEqual([]);

  // As rows, and in order: each chart in its box, with what is drawn in it.
  const charts = [
    { view: `t=all&by=project&m=cost.sum&${chip}&col=none`, chart: dashboard.rowsChart },
    { view: `t=all&by=pturn&p=order&m=cost.sum&${chip}&col=none`, chart: dashboard.series },
  ];
  for (const { view, chart } of charts) {
    await dashboard.go(dashboardAddress(view));
    await expect(chart).toBeVisible();
    await dashboard.settled();
    await mark(chart);
    const left = { box: await chart.boundingBox(), drawn: await chart.innerHTML() };
    expect(left.drawn).toMatch(/<(path|rect) /);
    await away(page);
    await back(page);
    await isMarked(chart);
    expect({ box: await chart.boundingBox(), drawn: await chart.innerHTML() }).toEqual(left);
  }

  // A walk while the page is hidden.
  await dashboard.go(dashboardAddress(`t=all&by=call&p=table&m=cost.sum&m=tokens.sum&${chip}&col=none`));
  await expect(dashboard.tableRows).toHaveCount(TALLY.calls);
  await dashboard.settled();
  await away(page);
  const meanwhile = dashboard.dashboardReads();
  await collection.loadScenario('tally', { 'recipe-box': ids[2], 'bike-log': ids[3] });
  const heard = waitForSseEvent(page, { streamId: 'collection_changed', phase: 'message', event: 'collection_changed' });
  expect((await collection.walk()).announced).toBe(true);
  await heard;
  await page.evaluate(() => undefined);
  expect(meanwhile()).toEqual([]);
  await expect(dashboard.tableRows).toHaveCount(TALLY.calls);
  await back(page);
  await expect(dashboard.tableRows).toHaveCount(TALLY.calls * 2);
});

test('the Environments popup that was open closes as the app is hidden, and an environment that it makes meanwhile has its row in sight as it opens again', { tag: '@live' }, async ({
  page,
  people,
  controller,
  chatScreen,
}) => {
  await people.signIn();
  const repo = `aa/${makeUnique('Created')}`;
  await controller.repositories([repo]);
  await chatScreen.open();
  await away(page);
  await back(page);
  const { popup } = chatScreen;
  await chatScreen.list.envs.click();
  await popup.plus.click();
  await popup.createFind.fill(repo.split('/')[1]!);
  await popup.repo(repo).click();
  const answer = page.waitForResponse((response) => response.request().method() === 'POST' && new URL(response.url()).pathname === '/api/projects/ui/environments');
  const land = await holdAnswers(page, '/api/projects/ui/environments');
  const asked = page.waitForRequest((request) => request.method() === 'POST' && new URL(request.url()).pathname === '/api/projects/ui/environments');
  await askOf(page, 'chats.envs.popup.create.repo.ask').yes.click();
  await asked;

  // By the browser's history, since a press on the bar closes the popup by itself.
  await page.goForward();
  await isAway(page);
  await expect(popup.root).toHaveCount(0);
  await land();
  const { env_id: id } = (await (await answer).json()) as { env_id: string };
  await back(page);
  await expect(popup.root).toHaveCount(0);
  await chatScreen.list.envs.click();
  await expect(popup.env(id)).toBeInViewport({ ratio: 1 });
  await controller.removeEnvironment(id);
});

test('the field of a new project has the focus as the app is shown, where its page was loaded again while it was hidden', { tag: '@flow' }, async ({
  page,
  people,
  shell,
  definitionChat,
  outage,
  hearing,
  pageServer,
}) => {
  await people.signIn();
  await shell.open('/projects/draft-new');
  await expect(definitionChat.field).toBeFocused();
  await definitionChat.field.blur();
  await away(page);
  await mark(definitionChat.field);
  await pageServer.release();
  await outage.drop();
  await hearing.lost();
  await outage.end();
  await expect(definitionChat.field).toBeAttached();
  await expect(definitionChat.field).not.toHaveAttribute('data-marked');
  await shell.listening();
  await expect(frameOf(page)).toBeHidden();
  await expect(definitionChat.field).not.toBeFocused();

  await back(page);
  await expect(definitionChat.field).toBeFocused();
  await page.keyboard.type('Pack the stove.');
  await definitionChat.expectWords('Pack the stove.');
});

test('the project list that was slid in is closed as the person is back', { tag: '@flow' }, async ({ page, people, projects, shell, timeline }) => {
  await page.setViewportSize({ width: 1000, height: 800 });
  const me = await people.signIn();
  const id = await projects.make({ name: makeUnique('Narrow'), members: [me.handle!] });
  await timeline.open(id);
  await shell.drawerToggle.click();
  await expect(shell.side).toBeVisible();
  await away(page);
  await back(page);
  await expect(page).toHaveURL(projectAddress(id));
  await expect(shell.side).toBeHidden();
});

test.describe('On a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('the home comes back at its place with Pilot’s bar and the navigation at once', { tag: '@flow' }, async ({ page, people, projects, projectList, shell, around }) => {
    const me = await people.signIn();
    const names = Array.from({ length: 14 }, (_, index) => `${makeUnique('Home')} ${index}`);
    for (const name of names) await projects.makeWithSession({ name, members: [me.handle!] });
    await shell.open('/');
    await expect(projectList.tab(names.at(-1)!)).toBeAttached();
    await shell.homeList.evaluate((list) => list.scrollTo({ top: 150 }));
    await expect.poll(() => placeOf(shell.homeList)).toBe(150);
    await mark(shell.homeList);

    await away(page);
    await expect(around.homeHead).toHaveCount(0);
    // Each time that the page around changes, whether the frame shows without the bar or the navigation.
    await topPage(page).evaluate(() => {
      const watched = { bare: 0 };
      (window as unknown as { watched: typeof watched }).watched = watched;
      const has = (testId: string) => document.querySelector(`[data-testid="${testId}"]`);
      new MutationObserver(() => {
        const shows = getComputedStyle(has('shell.frame.projects')!).display !== 'none';
        if (shows && (has('shell.home-head') === null || has('shell.tabs') === null)) watched.bare += 1;
      }).observe(document.body, { subtree: true, childList: true, attributes: true });
    });
    await back(page);
    await expect(around.homeHead).toBeVisible();
    await expect(around.tabs).toBeVisible();
    await isMarked(shell.homeList);
    expect(await placeOf(shell.homeList)).toBe(150);
    await shell.homeList.evaluate(() => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn))));
    expect(await topPage(page).evaluate(() => (window as unknown as { watched: { bare: number } }).watched.bare)).toBe(0);
  });
});
