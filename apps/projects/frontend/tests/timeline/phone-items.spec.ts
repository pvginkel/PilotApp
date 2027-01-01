/**
 * An item on a phone (F94.2, F13.9). Its address opens the project's Timeline tab at the item, as
 * off a phone: its top at the top of the view and flashed, its option rows a thumb's height,
 * answered in place; a notification's link reached cold lies over the home, and an item's address
 * followed on the project's screen, a quote's chip on the Chat tab and a claimed action's link
 * among them, goes back to the Timeline's entry and takes its place, so that Back past the home
 * leaves the app (F98.5). A block's address opens the Timeline tab at the block, its section's
 * heading at the top of the view, or a card's document at it; one naming no item leaves the
 * Timeline at its end. A tap on a done line opens its view, whose head carries Discuss; a done work
 * item's Debrief stays on its line, its tap opening the debrief as a view, and its session log's view
 * carries it in its head, pushing the debrief over the log (F26.6, F26.9). What else a done line shows
 * and takes under a finger is item-line-phone.touch.test.tsx's and item.browser.test.tsx's, how an
 * item's head wraps item-head-phone.browser.test.tsx's, its dots and Urgent's triangle
 * item-head.browser.test.tsx's, in src/components/timeline.
 */

import { randomUUID } from 'node:crypto';
import type { Locator } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { expectNoFlash, holdFlashes } from '../support/flash';
import { makeUnique } from '../support/helpers';
import { BLOCK_MARGIN, ITEM_MARGIN } from '../support/landing';
import { debriefAddress } from '../support/page-objects/debrief-page';
import { documentAddress } from '../support/page-objects/overlay-page';
import { sessionLogAddress } from '../support/page-objects/session-log-page';
import { addressOf } from '../support/page-objects/timeline-page';
import { projectAddress, type Projects } from '../support/projects';
import { PHONE_ZOOM } from '../support/screen';

const SHELTERS = ['Dome', 'Tunnel', 'Tarp', 'Hammock', 'Bivvy', 'Cabin'];
const DECISION = `Which shelter do we take?\n\n\`\`\`decision id=D1\noptions:\n${SHELTERS.map((shelter) => `  - ${shelter}`).join('\n')}\n\`\`\`\n`;
const WORDS = Array.from({ length: 160 }, (_, index) => `word${index}`).join(' ');
// A document of two asks, long enough to stand on the timeline as a card.
const TRIP = `---\nsummary: Where we go.\n---\n\n${WORDS}\n\n## Book the van\n\n\`\`\`action id=A1\n\`\`\`\n\n## Pack the stove\n\n\`\`\`action id=A2\n\`\`\`\n`;
const AT = 'at: 2026-10-20T09:00:00Z';
const STOPS = Array.from({ length: 30 }, (_, index) => `Stop ${index + 1}.`).join('\n\n');
// A short document of three asks, drawn inline: two sections Pilot settled, each folded to its line, the last far below the view's fold.
const ROUTE = [
  '## Which tent?\n',
  `\`\`\`decision id=D1\noptions:\n  - Dome\n  - Tunnel\nanswer: Dome\nby: agent\n${AT}\n\`\`\`\n`,
  '## Book the van\n',
  '```action id=A1\n```\n',
  `${STOPS}\n`,
  '## Where do we pitch?\n',
  `\`\`\`question id=Q1\nanswer: Lake Garda\nby: agent\n${AT}\n\`\`\`\n`,
].join('\n');
const ROTATING = 'Rotating the CI token';
const CUT_OVER_PATH = '/work/Example/cut-over.md';
const CUT_OVER = '# The cut-over\n\n```action id=A1\nanswer: Pilot does it\nby: agent\nat: 2026-10-20T09:00:00Z\n```\n\n```decision id=D1\noptions:\n  - Friday\n  - Monday\n```\n';
const PHONE = { width: 390, height: 844 };
/** A page of the app's origin outside the app. */
const OUTSIDE = '/manifest.json';
const NOTICE = 'A notice that takes\n\na few lines\n\nof the timeline.\n';

/** Enough notices after what is placed that a jump to it can put it at the top of the view. */
async function notices(projects: Projects, id: string): Promise<void> {
  for (let index = 0; index < 8; index += 1) {
    await projects.place(id, { kind: 'notice', title: `Notice ${index + 1}`, text: NOTICE });
  }
}

const box = async (locator: Locator) => (await locator.boundingBox())!;

test.describe('An item’s address on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('a notification’s link reached cold opens the project’s Timeline tab at the item, its top at the top of the view, flashed, its option rows a thumb’s height; Back and the head’s arrow show the home, never the project before', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    phoneTabs,
    shell,
  }) => {
    const me = await people.signIn();
    const before = await projects.makeWithSession({ name: makeUnique('Before'), members: [me.handle!] });
    const id = await projects.makeWithSession({ name: makeUnique('Shelter'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which shelter?', text: DECISION });
    await notices(projects, id);
    await timeline.open(before);
    // A notification's link is the item's full link (F94.2).
    const link = await projects.linkAt(addressOf(id, decision));

    await holdFlashes(page);
    await timeline.openAtPath(link);
    const item = timeline.item(decision);
    await expect(page).toHaveURL(link);
    await expect(overlay.root).toHaveCount(0);
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await expect(item.root).toHaveClass(/\bflash\b/);
    await expect.poll(async () => Math.abs((await timeline.topOf(item.root)) - ITEM_MARGIN * PHONE_ZOOM)).toBeLessThanOrEqual(1);
    await expect(item.root).toHaveAttribute('data-state', 'open');
    await expect(item.block.options).toHaveCount(SHELTERS.length);
    for (const row of [...(await item.block.options.all()), item.block.other]) {
      expect((await row.boundingBox())!.height).toBeGreaterThanOrEqual(48);
    }

    await page.goBack();
    await expect(page).toHaveURL('/projects');
    await expect(shell.home).toBeVisible();
    await page.goForward();
    await expect(page).toHaveURL(link);
    await expect(item.root).toBeVisible();
    await shell.homeButton.tap();
    await expect(page).toHaveURL('/projects');
    await expect(shell.home).toBeVisible();
  });

  test('answered on the Timeline tab as anywhere on the timeline, the item is its done line, whose tap opens its document as a view over the Timeline at the item', { tag: ['@core', '@flow'] }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Answered'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which shelter?', text: DECISION });
    await timeline.openAt(id, decision);
    const item = timeline.item(decision);

    // A tap only chooses: its Send answers.
    await item.block.option('Tunnel').tap();
    await expect(item.block.option('Tunnel')).toHaveAttribute('data-chosen', 'true');
    await expect(item.root).toHaveAttribute('data-state', 'open');
    await item.block.answerSend.tap();
    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.said).toHaveText('Tunnel');

    await item.lineTitle.tap();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, decision)));
    await expect(overlay.discuss).toBeVisible();
    await overlay.back.tap();
    await expect(overlay.root).toHaveCount(0);
    await expect(page).toHaveURL(await projects.linkAt(addressOf(id, decision)));
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await expect(item.said).toHaveText('Tunnel');
  });

  test('a block’s address opens the Timeline tab at the block, its folded section opened, its section’s heading at the top of the view and the block flashed; a card’s opens its document at it; one naming no item leaves the Timeline at its end', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Blocks'), members: [me.handle!] });
    const route = await projects.place(id, { kind: 'document', title: 'The route', text: ROUTE });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: TRIP });
    await notices(projects, id);

    await holdFlashes(page);
    await timeline.openAt(id, route, 'Q1');
    const item = timeline.item(route);
    const pitch = item.blockAt('Q1');
    await expect(overlay.root).toHaveCount(0);
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await expect(pitch.root).toHaveClass(/\bflash\b/);
    await expect(item.settledLine('Q1').root).toHaveCount(0);
    await expect(item.settledLine('D1').root).toHaveCount(1);
    await expect.poll(async () => Math.abs((await timeline.topOf(item.settledHead('Q1').root)) - BLOCK_MARGIN * PHONE_ZOOM)).toBeLessThanOrEqual(1);

    await page.goto(addressOf(id, trip, 'A1'));
    await expect(overlay.document).toBeVisible();
    await expect(overlay.blockAt('A1').root).toBeInViewport();

    await timeline.openAt(id, randomUUID());
    await expect(overlay.root).toHaveCount(0);
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);
    await expectNoFlash(timeline.root);
  });

  test('an item’s address followed from the Chat tab, a quote’s chip, takes the place of the Timeline’s entry: Back shows the home, and Back past the home leaves the app, never showing the project again', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    chat,
    chats,
    phoneTabs,
    shell,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Followed'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which shelter?', text: DECISION });
    await notices(projects, id);
    await chats.start(id, `<quoted_item id="${decision}">Which shelter?</quoted_item id="${decision}"> Still open?`);
    // A page outside the app, which Back past the home shows.
    await page.goto(OUTSIDE);
    await timeline.open(id);

    await phoneTabs.tab('chat').tap();
    await expect(phoneTabs.tab('chat')).toHaveAttribute('aria-selected', 'true');
    await holdFlashes(page);
    await chat.quotes.first().tap();
    await expect(page).toHaveURL(await projects.linkAt(addressOf(id, decision)));
    await expect(overlay.root).toHaveCount(0);
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await expect(timeline.item(decision).root).toHaveClass(/\bflash\b/);
    await page.goBack();
    await expect(page).toHaveURL('/projects');
    await expect(shell.home).toBeVisible();
    await page.goBack();
    await expect(page).toHaveURL(OUTSIDE);
  });

  test('a claimed action’s link goes to the work item that does it on the Timeline, flashed, in the Timeline’s entry’s place', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    controller,
    chats,
    timeline,
    overlay,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Claimed'), members: [me.handle!] });
    const work = await projects.startWork(id, { title: 'Planning the cut-over', brief: 'Plan the cut-over.', cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(id, work)).state).toBe('running');
    const { id: environment } = await projects.environment(id, work);
    await controller.putFile(environment, CUT_OVER_PATH, CUT_OVER);
    const document = await projects.register(work, CUT_OVER_PATH);
    const passed = await chats.passing(id);
    await controller.finish(environment, 'claude-1');
    await expect.poll(async () => (await projects.item(id, document)).awaiting_read).toBe(false);
    await passed();
    const rotating = await projects.startWork(id, { title: ROTATING, brief: 'Rotate the CI token.', cwd: '/work/Example', claims: [`${document}/A1`] });
    await page.goto(OUTSIDE);
    await timeline.open(id);

    await holdFlashes(page);
    await timeline.item(document).blockAt('A1').held.pilots.tap();
    await expect(page).toHaveURL(await projects.linkAt(addressOf(id, rotating)));
    await expect(overlay.root).toHaveCount(0);
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await expect(timeline.item(rotating).root).toHaveClass(/\bflash\b/);
    await expect(timeline.item(rotating).root).toBeInViewport();
    await page.goBack();
    await expect(page).toHaveURL('/projects');
    await page.goBack();
    await expect(page).toHaveURL(OUTSIDE);
  });
});

test.describe('A done line on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('a work item’s with a debrief keeps the Debrief, whose tap opens the debrief as a view over the whole screen; its session log’s view carries it in its head, pushing the debrief over the log, and Back takes each off', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    timeline,
    sessionLog,
    debrief,
    projectHead,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Debriefed'), members: [me.handle!] });
    const work = await projects.startWork(id, { title: 'Surveying the stylesheets', brief: 'Survey the stylesheets.', cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(id, work)).state).toBe('running');
    await projects.debrief(work, 'It went well, if slowly.');
    await projects.transition(id, 'finished');
    await timeline.open(id);
    const item = timeline.item(work);

    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.open).toHaveCount(0);
    await expect(item.debrief).toBeVisible();
    // On the line's one row, overhanging it as its buttons do.
    const [line, debriefed] = await Promise.all([box(item.line), box(item.debrief)]);
    expect(debriefed.y + debriefed.height / 2).toBeGreaterThan(line.y);
    expect(debriefed.y + debriefed.height / 2).toBeLessThan(line.y + line.height);
    expect(debriefed.x + debriefed.width).toBeLessThanOrEqual((await box(item.lineTime)).x);

    await item.debrief.tap();
    await expect(page).toHaveURL(debriefAddress(id, work));
    await expect(debrief.title).toHaveText('Debrief');
    await expect(debrief.item).toHaveText('Surveying the stylesheets');
    await expect(debrief.text).toHaveText('It went well, if slowly.');
    await expect(debrief.back).toBeVisible();
    await expect(debrief.close).toHaveCount(0);
    const [view, head, tabs] = await Promise.all([debrief.overlay, projectHead.root, phoneTabs.root].map(async (each) => (await each.boundingBox())!));
    expect(view).toMatchObject({ x: 0, y: head.y, width: PHONE.width });
    expect(view.y + view.height).toBe(tabs.y + tabs.height);
    await debrief.back.tap();
    await expect(debrief.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(id));

    await item.lineTitle.tap();
    await expect(page).toHaveURL(sessionLogAddress(id, work));
    await expect(sessionLog.debrief).toBeVisible();
    await expect(sessionLog.debrief).toHaveAttribute('title', 'Debrief');
    const [debriefButton, link, discuss] = await Promise.all([box(sessionLog.debrief), box(sessionLog.link), box(sessionLog.discuss)]);
    expect(debriefButton.x).toBeLessThan(link.x);
    expect(link.x).toBeLessThan(discuss.x);
    for (const each of [debriefButton, link]) expect(each.y).toBeCloseTo(discuss.y, 0);
    await sessionLog.debrief.tap();
    await expect(page).toHaveURL(debriefAddress(id, work));
    await expect(debrief.text).toHaveText('It went well, if slowly.');
    await debrief.back.tap();
    await expect(page).toHaveURL(sessionLogAddress(id, work));
    await expect(sessionLog.log).toBeVisible();
    await sessionLog.overlay.getByTestId('overlay.back').tap();
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(id));
  });
});
