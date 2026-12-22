/**
 * An item's title on the timeline: one line on every kind that draws one, a decision's, a
 * question's, an action's, a notice's, a confirmation's, a document's inline and on its card, a work
 * item's, a wait's, the archive question's, a debrief's notice's and a conversation's box's, on a
 * phone too; cut with an ellipsis where it is longer, the whole title its tooltip, a card's Did not
 * load staying in its line. A folded item's cut is measured against the one-line title, so that a
 * long title's fold cuts its text where a short one's does.
 */

import type { Locator, Page } from '@playwright/test';
import type { FormTestEvent } from '@/lib/test/test-events';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';

const DECISION = '```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n';
const QUESTION = '```question id=Q1\n```\n';
const ACTION = '```action id=A1\n```\n';
const CONFIRMATION = 'The tag is cut.\n\n```decision id=C1\ntype: confirmation\nproposal: Push the release to production\nbecause: auto-pilot-off\n```\n';
const TRIP = `## Which tent?\n\n${DECISION}\n## Where do we pitch?\n\n${QUESTION}`;
const LONG = Array.from({ length: 12 }, (_, index) => `Paragraph ${index + 1}: tie the tent down before the wind turns.`).join('\n\n') + '\n';
/** A title past any row's width, the kind's name before it, within a debrief's subject's 120 characters. */
const long = (what: string) => `${what}: the three campsites along the northern shore of the lake, the ferry times and the shade at each`;
/** A registered document's file, its name the card's title while its text gives none. */
const FILE = 'the-three-campsites-along-the-northern-shore-the-ferry-times-and-the-shade-at-each.md';
const HOUR = 60 * 60 * 1000;
// eslint-disable-next-line no-restricted-properties -- A wait's times are real ones, counted from now.
const ahead = (ms: number) => new Date(Date.now() + ms).toISOString();
const PHONE = { width: 390, height: 844 };

/** The lines the title's box stands on, and whether its text runs past its width. */
const shapeOf = (title: Locator) =>
  title.evaluate((each) => ({
    lines: Math.round(each.clientHeight / parseFloat(getComputedStyle(each).lineHeight)),
    cut: each.scrollWidth > each.clientWidth,
  }));

/** The title stands on one line, cut with an ellipsis where it is longer, its whole text its tooltip. */
async function expectOneLine(title: Locator, whole: string, cut = true) {
  await expect(title).toHaveText(whole);
  await expect(title).toHaveAttribute('title', whole);
  await expect(title).toHaveCSS('white-space', 'nowrap');
  await expect(title).toHaveCSS('text-overflow', 'ellipsis');
  expect(await shapeOf(title)).toEqual({ lines: 1, cut });
}

/** A fold's write has settled: until then the app takes no other press that writes (use-press.ts). */
const folded = (page: Page) => waitTestEvent<FormTestEvent>(page, 'form', (event) => event.formId === 'timeline.fold' && event.phase === 'success');

test.describe('An item’s title on the timeline', () => {
  test('stands on one line, cut with an ellipsis, the whole title its tooltip: a decision’s, a question’s, an action’s, a notice’s, a confirmation’s, a document’s inline and on its card, a wait’s and a conversation’s box’s', async ({
    people,
    projects,
    timeline,
    waits,
    conversations,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Titles'), members: [me.handle!] });
    const placed: [string, string][] = [];
    for (const [kind, text] of [
      ['decision', DECISION],
      ['question', QUESTION],
      ['action', ACTION],
      ['notice', 'Tie the tent down.\n'],
      ['confirmation', CONFIRMATION],
      ['document', TRIP],
      ['review', 'Read the plan through.\n'],
    ] as const) {
      placed.push([await projects.place(id, { kind, title: long(kind), text }), long(kind)]);
    }
    placed.push([await waits.add(id, { kind: 'timed_wait', title: long('wait'), due_at: ahead(3 * HOUR) }), long('wait')]);
    const { caller } = await conversations.caller('RecipeBox-2');
    const { conversation } = await caller.start(id, long('conversation'));
    await timeline.open(id);

    for (const [item, title] of placed) await expectOneLine(timeline.item(item).title, title);
    // The review's title stands on its card.
    await expect(timeline.item(placed[6][0]).card.root).toBeVisible();
    // The box's title is the link to its transcript, cut in the title's line.
    await expectOneLine(timeline.conversation(conversation).title.locator('..'), long('conversation'));
  });

  test('a work item’s stands on one line too, cut with an ellipsis, the whole title its tooltip', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Work'), members: [me.handle!] });
    const work = await projects.startWork(id, { title: long('work'), brief: 'Survey.', cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(id, work)).state).toBe('running');
    await timeline.open(id);

    await expectOneLine(timeline.item(work).title, long('work'));
  });

  test('the archive question’s and a debrief’s notice’s stand on one line, the whole title their tooltip', async ({ people, projects, controller, chats, timeline }) => {
    const me = await people.signIn();
    const finished = await projects.makeWithSession({ name: makeUnique('Asked'), members: [me.handle!] });
    await projects.transition(finished, 'finished');
    const question = (await projects.timeline(finished)).items.at(-1)!;
    await timeline.open(finished);
    await expectOneLine(timeline.item(question.id).title, 'Archive the project?', false);

    // A work item whose debrief completes its subject: the end of the pass after its turn places the notice.
    const id = await projects.make({ name: makeUnique('Debriefs'), members: [me.handle!] });
    const work = await projects.startWork(id, { title: 'Running the slice', brief: 'Survey the search page.', cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(id, work)).state).toBe('running');
    const { id: environment } = await projects.environment(id, work);
    await projects.debrief(work, 'It went well, if slowly.', undefined, { subject: long('subject') });
    const passed = await chats.passing(id);
    await controller.finish(environment, 'claude-1');
    await expect.poll(async () => (await projects.item(id, work)).done?.cause).toBe('turn_ended');
    await passed();
    const notice = (await projects.timeline(id)).items.find((item) => item.kind === 'debrief_notice')!;
    await timeline.open(id);

    await expectOneLine(timeline.item(notice.id).title, `Debrief · ${long('subject')}`);
  });

  test('a document’s card whose read failed keeps Did not load in its title’s line, the file’s name cut before it', async ({ people, projects, controller, chats, timeline }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Unread'), members: [me.handle!] });
    const work = await projects.startWork(id, { title: 'Surveying the camp', brief: 'Survey the camp.', cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(id, work)).state).toBe('running');
    const { id: environment } = await projects.environment(id, work);
    await controller.putFile(environment, `/work/Example/${FILE}`, '# The survey\n\nNine of ten want the lake.\n');
    const survey = await projects.register(work, `/work/Example/${FILE}`);
    // The file is moved after it was registered, so that its read at the run's end fails.
    await controller.removeFile(environment, `/work/Example/${FILE}`);
    const passed = await chats.passing(id);
    await controller.finish(environment, 'claude-1');
    await passed();
    await expect.poll(async () => (await projects.item(id, survey)).awaiting_read).toBe(false);
    await timeline.open(id);

    const item = timeline.item(survey);
    await expect(item.card.didNotLoad).toHaveText('Did not load');
    await expectOneLine(item.title, FILE);
    const [title, chip, card] = await Promise.all([item.title.boundingBox(), item.card.didNotLoad.boundingBox(), item.card.root.boundingBox()]);
    expect(chip!.y).toBeGreaterThanOrEqual(title!.y);
    expect(chip!.y + chip!.height).toBeLessThanOrEqual(title!.y + title!.height);
    expect(chip!.x).toBeGreaterThan(title!.x + title!.width);
    expect(chip!.x + chip!.width).toBeLessThanOrEqual(card!.x + card!.width);
  });

  test('folded, a long title’s item cuts its text where a short title’s does', async ({ page, people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Fold'), members: [me.handle!] });
    const short = timeline.item(await projects.place(id, { kind: 'notice', title: 'Storm tonight', text: LONG }));
    const longer = timeline.item(await projects.place(id, { kind: 'notice', title: long('notice'), text: LONG }));
    await timeline.open(id);

    for (const item of [short, longer]) {
      await item.kind.click();
      await expect(item.root).toHaveAttribute('data-folded', 'true');
      await folded(page);
    }
    const textAt = async (item: typeof short) => (await item.text.boundingBox())!.y - (await item.root.boundingBox())!.y;
    expect(await textAt(longer)).toBeCloseTo(await textAt(short), 1);
    expect((await longer.root.boundingBox())!.height).toBeCloseTo((await short.root.boundingBox())!.height, 1);
    expect((await shapeOf(longer.title)).lines).toBe(1);
  });

  test.describe('on a phone', () => {
    test.use({ viewport: PHONE });

    test('stands on one line, cut with an ellipsis, the whole title its tooltip, a document’s card’s too', async ({ people, projects, timeline }) => {
      const me = await people.signIn();
      const id = await projects.makeWithSession({ name: makeUnique('Phone'), members: [me.handle!] });
      const decision = await projects.place(id, { kind: 'decision', title: long('decision'), text: DECISION });
      const review = await projects.place(id, { kind: 'review', title: long('review'), text: 'Read the plan through.\n' });
      await timeline.open(id);

      await expectOneLine(timeline.item(decision).title, long('decision'));
      await expect(timeline.item(review).card.root).toBeVisible();
      await expectOneLine(timeline.item(review).title, long('review'));
    });
  });
});
