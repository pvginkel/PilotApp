/**
 * An item on a phone (F94.2, F13.9). Its address opens the project's Timeline tab at the item, as
 * off a phone: its top at the top of the view and flashed, its option rows a thumb's height and
 * Other's console kept above the keyboard while it is typed in, answered in place; a notification's
 * link reached cold lies over the home, and an item's address followed on the project's screen, a
 * quote's chip on the Chat tab and a claimed action's link among them, goes back to the Timeline's
 * entry and takes its place, so that Back past the home leaves the app (F98.5). A block's address
 * opens the Timeline tab at the block, its section's heading at the top of the view, or a card's
 * document at it; one naming no item leaves the Timeline at its end. A done line shows Undo alone
 * among its actions, and a tap on it opens its view, whose head carries Discuss, its title the way
 * in from the keyboard; Undo undoes and opens nothing. A done work item's Debrief stays on its
 * line, its tap opening the debrief as a view, and its session log's view carries it in its head,
 * pushing the debrief over the log (F26.6, F26.9). An item's head keeps Discuss at the end of its
 * first line however the rest wraps, and puts "for <user>" on a line of its own under the rest, led
 * by its icon, on every kind; no row of it ends on a dot, each dot going with the part after it, a
 * part wider than the row wrapping behind its dot; and Urgent's triangle stands centred on the
 * capitals of the head's text, as the kind's icon. Off a phone the line keeps its actions under the
 * mouse, and the address is as it was.
 */

import { randomUUID } from 'node:crypto';
import type { Locator } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique, makeUniqueToken } from '../support/helpers';
import { BLOCK_MARGIN, ITEM_MARGIN } from '../support/landing';
import { debriefAddress } from '../support/page-objects/debrief-page';
import { documentAddress } from '../support/page-objects/overlay-page';
import { sessionLogAddress } from '../support/page-objects/session-log-page';
import { addressOf, attachmentAddress, dotsEndingARow, type TimelinePage } from '../support/page-objects/timeline-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';
import { PHONE_ZOOM } from '../support/screen';
import type { Waits } from '../support/waits';
import type { components } from '@/lib/api/generated/types';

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

type ItemKind = components['schemas']['InventedItemCreateSchema.6d6b324']['kind'];
const box = async (locator: Locator) => (await locator.boundingBox())!;

test.describe('An item’s address on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('a notification’s link reached cold opens the project’s Timeline tab at the item, its top at the top of the view, flashed, its option rows a thumb’s height; Back and the head’s arrow show the home, never the project before', async ({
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
    await expect(page).toHaveURL('/');
    await expect(shell.home).toBeVisible();
    await page.goForward();
    await expect(page).toHaveURL(link);
    await expect(item.root).toBeVisible();
    await shell.homeButton.tap();
    await expect(page).toHaveURL('/');
    await expect(shell.home).toBeVisible();
  });

  test('answered on the Timeline tab as anywhere on the timeline, the item is its done line, whose tap opens its document as a view over the Timeline at the item', { tag: '@core' }, async ({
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

  test('on the Timeline tab, Other’s console stays above the keyboard while it is typed in, and sends the words as the answer', async ({
    page,
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Other'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which shelter?', text: DECISION });
    await notices(projects, id);
    await timeline.openAt(id, decision);
    const item = timeline.item(decision);
    await expect.poll(async () => Math.abs((await timeline.topOf(item.root)) - ITEM_MARGIN * PHONE_ZOOM)).toBeLessThanOrEqual(1);

    await item.block.other.tap();
    await expect(item.block.field).toBeFocused();
    // The keyboard opening: the page's viewport resizes its content to what the keyboard leaves.
    await page.setViewportSize({ width: PHONE.width, height: 300 });
    await expect(item.block.console).toBeInViewport({ ratio: 1 });
    // And the block's Send with it, in the row under the console.
    await expect(item.block.answerSend).toBeInViewport({ ratio: 1 });

    await item.block.field.fill('A tent from the neighbours');
    await item.block.answerSend.tap();
    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.said).toHaveText('A tent from the neighbours');
  });

  test('a block’s address opens the Timeline tab at the block, its folded section opened, its section’s heading at the top of the view and the block flashed; a card’s opens its document at it; one naming no item leaves the Timeline at its end', async ({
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
    await expect(timeline.root.locator('.fresh, .flash')).toHaveCount(0);
  });

  test('a quote’s chip on the Chat tab goes to the item on the Timeline tab, flashed; Back shows the home', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    chat,
    chats,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Quoted'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which shelter?', text: DECISION });
    await notices(projects, id);
    await chats.start(id, `<quoted_item id="${decision}">Which shelter?</quoted_item id="${decision}"> Still open?`);
    await timeline.open(id);

    await phoneTabs.tab('chat').tap();
    await chat.quotes.first().tap();
    await expect(page).toHaveURL(await projects.linkAt(addressOf(id, decision)));
    await expect(overlay.root).toHaveCount(0);
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    const item = timeline.item(decision);
    await expect(item.root).toHaveClass(/\bflash\b/);
    await expect.poll(async () => Math.abs((await timeline.topOf(item.root)) - ITEM_MARGIN * PHONE_ZOOM)).toBeLessThanOrEqual(1);
    await page.goBack();
    await expect(page).toHaveURL('/');
  });

  test('an item’s address followed from the Chat tab, a quote’s chip, takes the place of the Timeline’s entry: Back shows the home, and Back past the home leaves the app, never showing the project again', async ({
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
    await chat.quotes.first().tap();
    await expect(page).toHaveURL(await projects.linkAt(addressOf(id, decision)));
    await expect(overlay.root).toHaveCount(0);
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await expect(timeline.item(decision).root).toHaveClass(/\bflash\b/);
    await page.goBack();
    await expect(page).toHaveURL('/');
    await expect(shell.home).toBeVisible();
    await page.goBack();
    await expect(page).toHaveURL(OUTSIDE);
  });

  test('a claimed action’s link goes to the work item that does it on the Timeline, flashed, in the Timeline’s entry’s place', async ({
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

    await timeline.item(document).blockAt('A1').held.pilots.tap();
    await expect(page).toHaveURL(await projects.linkAt(addressOf(id, rotating)));
    await expect(overlay.root).toHaveCount(0);
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await expect(timeline.item(rotating).root).toHaveClass(/\bflash\b/);
    await expect(timeline.item(rotating).root).toBeInViewport();
    await page.goBack();
    await expect(page).toHaveURL('/');
    await page.goBack();
    await expect(page).toHaveURL(OUTSIDE);
  });
});

test.describe('An item’s head on a phone', () => {
  test.use({ viewport: PHONE });

  /** The link icon and Discuss stand side by side at the end of the head's first line, the line the kind's on (F187.2). */
  const discussOnFirstLine = async (head: Locator, kind: Locator, link: Locator, discuss: Locator) => {
    const [headBox, kindBox, linkBox, discussBox] = await Promise.all([box(head), box(kind), box(link), box(discuss)]);
    expect(discussBox.y).toBeCloseTo(headBox.y, 0);
    expect(linkBox.y).toBeCloseTo(discussBox.y, 0);
    expect(linkBox.x + linkBox.width).toBeCloseTo(discussBox.x, 0);
    expect(discussBox.x + discussBox.width).toBeCloseTo(headBox.x + headBox.width, 0);
    expect(Math.abs(discussBox.y + discussBox.height / 2 - (kindBox.y + kindBox.height / 2))).toBeLessThan(2);
  };

  /**
   * A project with an urgent item of every kind for Ben, the confirmation's reason long enough that
   * its head wraps before it, and a wait, opened; answers the items' ids in their order, and the
   * wait's.
   */
  const everyKind = async (people: People, projects: Projects, waits: Waits, timeline: TimelinePage): Promise<{ placed: string[]; wait: string }> => {
    const ben = makeUnique('ben', 8);
    await people.other(ben, 'Ben Example');
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Heads'), members: [me.handle!, ben] });
    const front = `---\nfor: ${ben}\nurgent: true\n---\n\n`;
    const cases: [ItemKind, string][] = [
      ['decision', `${front}\`\`\`decision id=D1\noptions:\n  - Dome\n  - Tunnel\n\`\`\`\n`],
      // A reason long enough that the head wraps before it.
      ['confirmation', `${front}\`\`\`decision id=C1\ntype: confirmation\nproposal: Grant the deploy key\nbecause: standing-grant\n\`\`\`\n`],
      ['question', `${front}\`\`\`question id=Q1\n\`\`\`\n`],
      ['action', `${front}Plug it in.\n\n\`\`\`action id=A1\n\`\`\`\n`],
      ['notice', `${front}Blue and green.\n`],
      ['review', `${front}Read it through.\n`],
      ['document', `${front}The camp, in two asks.\n\n\`\`\`action id=A1\n\`\`\`\n\n\`\`\`action id=A2\n\`\`\`\n`],
      // Long enough to leave a card.
      ['document', TRIP.replace('---\n', `---\nfor: ${ben}\nurgent: true\n`)],
    ];
    const placed: string[] = [];
    for (const [kind, text] of cases) placed.push(await projects.place(id, { kind, title: `A ${kind} for Ben`, text }));
    const key = `H${makeUniqueToken(6).toUpperCase()}`;
    const wait = await waits.add(id, { kind: 'card_wait', title: 'The night shift takes the cards', cards: [`${key}-1`], states: ['Done'] });
    await timeline.open(id);
    return { placed, wait };
  };

  test('puts “for <user>” on a line of its own under the rest, led by its icon, and keeps Discuss at the end of its first line however the rest wraps, on every kind', async ({
    people,
    projects,
    waits,
    timeline,
  }) => {
    const { placed, wait } = await everyKind(people, projects, waits, timeline);

    for (const each of placed) {
      const item = timeline.item(each);
      await expect(item.forUser).toHaveText('for Ben Example');
      await expect(item.forUser.locator('svg')).toBeVisible();
      await expect(item.urgent).toBeVisible();
      const [head, kind, chip] = await Promise.all([box(item.head), box(item.kind), box(item.forUser)]);
      expect(chip.y).toBeGreaterThanOrEqual(kind.y + kind.height);
      expect(chip.x).toBeCloseTo(head.x, 0);
      await discussOnFirstLine(item.head, item.kind, item.link, item.discuss);
    }
    const confirmation = timeline.item(placed[1]);
    const [kind, why] = await Promise.all([box(confirmation.kind), box(confirmation.why)]);
    expect(why.y).toBeGreaterThanOrEqual(kind.y + kind.height);

    // A wait's request touches the link icon.
    const item = timeline.item(wait);
    await expect(item.forUser).toHaveCount(0);
    await discussOnFirstLine(item.head, item.kind, item.link, item.discuss);
    const [request, link] = await Promise.all([box(item.wait.request), box(item.link)]);
    expect(request.x + request.width).toBeCloseTo(link.x, 0);
  });

  test('ends no row on a dot, each dot going with the part after it, a reason wider than the row wrapping behind its dot, on every kind', async ({
    page,
    people,
    projects,
    waits,
    timeline,
  }) => {
    const { placed, wait } = await everyKind(people, projects, waits, timeline);
    const confirmation = timeline.item(placed[1]);
    const dot = confirmation.head.locator('.sep').last();
    const rows = async () => {
      const [kind, at, why] = await Promise.all([box(confirmation.kind), box(dot), box(confirmation.why)]);
      return { kind, at, why };
    };

    for (const each of [...placed, wait]) expect(await dotsEndingARow(timeline.item(each).head)).toBe(0);
    // The reason starts the head's second row behind its dot, on one line.
    const wide = await rows();
    expect(wide.at.y).toBeGreaterThanOrEqual(wide.kind.y + wide.kind.height - 1);
    expect(wide.why.x).toBeGreaterThan(wide.at.x + wide.at.width);
    expect(wide.why.height).toBeCloseTo(wide.at.height, 0);

    // On the narrowest phone the reason is wider than the row: it wraps behind its dot, inside the card.
    await page.setViewportSize({ width: 280, height: 653 });
    await expect.poll(async () => (await rows()).why.height).toBeGreaterThan(wide.why.height + 20);
    for (const each of [...placed, wait]) {
      const item = timeline.item(each);
      expect(await dotsEndingARow(item.head)).toBe(0);
      expect(await item.head.evaluate((element) => element.scrollWidth - element.clientWidth)).toBeLessThanOrEqual(0);
    }
    const narrow = await rows();
    expect(narrow.why.y).toBeCloseTo(narrow.at.y, 0);
    expect(narrow.why.x).toBeGreaterThan(narrow.at.x + narrow.at.width);
  });

  test('stands Urgent’s triangle centred on the capitals of the head’s text, as the kind’s icon, at its chip’s size, on every kind', async ({
    people,
    projects,
    waits,
    timeline,
  }) => {
    const { placed } = await everyKind(people, projects, waits, timeline);

    for (const each of placed) {
      const item = timeline.item(each);
      await expect(item.urgent).toBeVisible();
      const [kind, triangle] = await Promise.all([box(item.kind.locator('.icon')), box(item.urgent.locator('.icon'))]);
      // Level with the kind's icon, a whole number of the head's 28 px rows under it where the head wraps.
      const under = triangle.y + triangle.height / 2 - (kind.y + kind.height / 2);
      const row = 28 * PHONE_ZOOM;
      expect(Math.abs(under - row * Math.round(under / row))).toBeLessThan(0.1);
      expect(triangle.height).toBeCloseTo(12 * PHONE_ZOOM, 1);
      expect(triangle.width).toBeCloseTo(12 * PHONE_ZOOM, 1);
    }
  });

  test('of a work item keeps the link icon and Discuss at the end of its first line, Session log and Stop beside them, touching', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Work head'), members: [me.handle!] });
    const work = await projects.startWork(id, { title: 'Surveying the stylesheets', brief: 'Survey the stylesheets.', cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(id, work)).state).toBe('running');
    await timeline.open(id);
    const item = timeline.item(work);

    await expect(item.work.running).toBeVisible();
    await discussOnFirstLine(item.head, item.kind, item.link, item.discuss);
    const [log, stop, link] = await Promise.all([box(item.work.sessionLog), box(item.work.stop), box(item.link)]);
    expect(stop.y).toBeCloseTo(link.y, 0);
    expect(log.y).toBeCloseTo(link.y, 0);
    expect(log.x + log.width).toBeCloseTo(stop.x, 0);
    expect(stop.x + stop.width).toBeCloseTo(link.x, 0);
  });
});

test.describe('A done line on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('shows Undo alone among its actions, its attachment, time and answer staying; a tap on it opens its document as a view with Discuss, on its attachment the attachment, and on Undo undoes, opening nothing', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Lines'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which shelter?', text: DECISION });
    const [notes] = await projects.attach(decision, [
      { title: 'Shelter notes', filename: 'shelter-notes.md', content_type: 'text/markdown', content: '# Shelters\n' },
    ]);
    await projects.answer(decision, 'D1', 'Tunnel');
    await timeline.open(id);
    const item = timeline.item(decision);

    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.lineKind).toBeVisible();
    await expect(item.lineTitle).toHaveText('Which shelter?');
    await expect(item.lineTime).toBeVisible();
    await expect(item.said).toHaveText('Tunnel');
    await expect(item.lineAttachment).toBeVisible();
    await expect(item.undo).toBeVisible();
    await expect(item.open).toHaveCount(0);
    await expect(item.lineDiscuss).toHaveCount(0);

    await item.said.tap();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, decision)));
    await expect(overlay.discuss).toBeVisible();
    await overlay.back.tap();
    await expect(overlay.root).toHaveCount(0);

    await item.lineAttachment.tap();
    await expect(page).toHaveURL(await projects.linkAt(attachmentAddress(id, decision, notes)));
    await overlay.back.tap();
    await expect(overlay.root).toHaveCount(0);

    await item.undo.tap();
    await expect(item.root).toHaveAttribute('data-state', 'open');
    await expect(overlay.root).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(id));
  });

  test('has its title as its way in from the keyboard and a screen reader, a link named by the title that opens its document’s view; a work item’s its session log’s', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    sessionLog,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Keys'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which shelter?', text: DECISION });
    const work = await projects.startWork(id, { title: 'Surveying the stylesheets', brief: 'Survey the stylesheets.', cwd: '/work/Example' });
    await projects.answer(decision, 'D1', 'Tunnel');
    await projects.transition(id, 'finished');
    await timeline.open(id);
    const item = timeline.item(decision);

    const link = item.line.getByRole('link', { name: 'Which shelter?' });
    await expect(link).toHaveAttribute('href', documentAddress(id, decision));
    await item.lineTitle.focus();
    await page.keyboard.press('Enter');
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, decision)));
    await expect(overlay.discuss).toBeVisible();
    await overlay.back.tap();
    await expect(overlay.root).toHaveCount(0);

    const line = timeline.item(work);
    await expect(line.root).toHaveAttribute('data-state', 'done');
    await expect(line.line.getByRole('link', { name: 'Surveying the stylesheets' })).toHaveAttribute('href', sessionLogAddress(id, work));
    await line.lineTitle.focus();
    await page.keyboard.press('Enter');
    await expect(page).toHaveURL(sessionLogAddress(id, work));
    await expect(sessionLog.discuss).toBeVisible();
  });

  test('a work item’s opens its session log as a view, whose head carries Discuss', async ({ page, people, projects, timeline, sessionLog }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Logged'), members: [me.handle!] });
    const work = await projects.startWork(id, { title: 'Surveying the stylesheets', brief: 'Survey the stylesheets.', cwd: '/work/Example' });
    await projects.transition(id, 'finished');
    await timeline.open(id);
    const item = timeline.item(work);

    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.open).toHaveCount(0);
    await expect(item.debrief).toHaveCount(0);
    await item.lineTitle.tap();
    await expect(page).toHaveURL(sessionLogAddress(id, work));
    await expect(sessionLog.discuss).toBeVisible();
    await expect(sessionLog.debrief).toHaveCount(0);
  });

  test('a work item’s with a debrief keeps the Debrief, whose tap opens the debrief as a view over the whole screen; its session log’s view carries it in its head, pushing the debrief over the log, and Back takes each off', async ({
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

test.describe('Off a phone', () => {
  test('a done line keeps Open and Discuss under the mouse, and a click on it off its title opens nothing; an item’s address goes to the item in the timeline', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Desk'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which shelter?', text: DECISION });
    await projects.answer(decision, 'D1', 'Tunnel');
    await timeline.openAt(id, decision);
    const item = timeline.item(decision);

    await expect(overlay.root).toHaveCount(0);
    await expect(item.root).toBeInViewport();
    await item.line.hover();
    await expect(item.open).toBeVisible();
    await expect(item.lineDiscuss).toBeVisible();
    await item.said.click();
    await expect(page).toHaveURL(await projects.linkAt(addressOf(id, decision)));
    await expect(overlay.root).toHaveCount(0);
  });
});
