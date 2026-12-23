/**
 * One landing for every way in (F185.6): a link of Pilot's, full or short, lands where an item's
 * address lands — an item at the item, under `items/` or `inbox/` whichever folder its file is
 * in, its words read for nothing (F185.2); a block at the block, a card's in its document; the
 * project document; an ask of the draft in the Draft tab, past Create in the project document; an
 * attachment by its path in its tab, its view on a phone. Today's addresses, by id and
 * `project-document`, land as they did. The address bar then holds the thing's full, current link,
 * the browser's entry replaced, so that Back leaves for where the address was reached from. A link
 * to another project lands in that project. A plan task's link lands in the plan's popover at its
 * step, the Plan tab on a phone; a plan note's under its step, its step's notes shown, or, the
 * plan's own, in the head's notes; each flashed. A link to a removed task, a struck note or an ask
 * the draft dropped opens the plan or the draft with a toast in the destructive colour that it is
 * gone, one that names nothing, by its link or by an item's id, says so, and either stays in the
 * bar as it stands. An attachment opened from its item stays the same tab or view as the bar takes
 * its link, its body at its scroll and the focus in it kept.
 */

import type { Locator, Page } from '@playwright/test';
import type { RouteTestEvent } from '@/lib/test/test-events';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';
import { BLOCK_MARGIN, ITEM_MARGIN } from '../support/landing';
import type { LinkReads } from '../support/link-reads';
import type { OverlayPage } from '../support/page-objects/overlay-page';
import { attachmentAddress, addressOf, type TimelinePage } from '../support/page-objects/timeline-page';
import { projectAddress, type AttachedFile, type Projects } from '../support/projects';
import { PHONE_ZOOM, setDesktopViewport } from '../support/screen';
import { underMiddle } from '../support/steps';

const DECISION = 'Which tent for the trip?\n\n```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n';
const NOTICE = 'A notice that takes\n\na few lines\n\nof the timeline.\n';
const WORDS = Array.from({ length: 160 }, (_, index) => `word${index}`).join(' ');
// A document of two asks, long enough to stand on the timeline as a card.
const TRIP = `---\nsummary: Where we go.\n---\n\n${WORDS}\n\n## Book the van\n\n\`\`\`action id=A1\n\`\`\`\n\n## Pack the stove\n\n\`\`\`action id=A2\n\`\`\`\n`;
const SLEEP = '# Summer trip\n\nA week by the lake.\n\n## Where do we sleep?\n\n```decision id=D1\noptions:\n  - Tent\n  - Cabin\n```\n';
const NOTES: AttachedFile = {
  title: 'Tent notes',
  filename: 'tent-notes.md',
  content_type: 'text/markdown',
  content: '# The tents we looked at\n\nThe dome is lighter.\n',
};
// Long enough that its view scrolls on either width.
const MAP: AttachedFile = {
  title: 'Camp map',
  filename: 'camp-map.md',
  content_type: 'text/markdown',
  content: `${Array.from({ length: 80 }, (_, index) => `Paragraph ${index + 1} of the map.`).join('\n\n')}\n`,
};
const PHONE = { width: 390, height: 844 };

type Status = 'done' | 'in_progress' | 'pending';
const note = (id: string, summary: string) => ({ id, summary, content: `Why ${summary.toLowerCase()}.` });
/** Fifty steps, the first in progress, the 25th with a note: more than the plan's popover shows at once, either way of the 25th. */
const STEPS = Array.from({ length: 50 }, (_, index) => ({
  id: `t${index + 1}`,
  title: `Step ${index + 1}`,
  status: (index === 0 ? 'in_progress' : 'pending') as Status,
  notes: index === 24 ? [note('n1', 'Pegs')] : [],
}));

/**
 * An attachment opened from its item's chip, at its address under the item's, while the landing's
 * read is held: its body scrolled and the focus on its Discuss, then the read let go. Once the
 * router has drawn the attachment's link, which the bar then holds, the body is the same, at its
 * scroll, and the focus still on Discuss.
 */
async function keptAsTheBarTakesItsLink(
  { page, projects, timeline, overlay, linkReads }: { page: Page; projects: Projects; timeline: TimelinePage; overlay: OverlayPage; linkReads: LinkReads },
  id: string,
): Promise<void> {
  const notice = await projects.place(id, { kind: 'notice', title: 'The camp', text: 'What we saw.\n' });
  const [map] = await projects.attach(notice, [MAP]);
  const { batch } = (await projects.item(id, notice)).attachments[0]!;
  const link = `${projectAddress(id)}/attachments/${batch}/camp-map.md`;
  await timeline.open(id);
  await linkReads.hold();

  await timeline.item(notice).attachment(map!).click();
  await expect(overlay.attachment.root).toContainText('Paragraph 80 of the map.');
  await overlay.body.evaluate((body) => body.scrollTo({ top: 300 }));
  await expect.poll(() => overlay.scrollTop()).toBeCloseTo(300, 0);
  await overlay.discuss.focus();
  const body = await overlay.body.elementHandle();
  await expect(page).toHaveURL(attachmentAddress(id, notice, map!));

  const drawn = waitTestEvent<RouteTestEvent>(page, 'route', (event) => event.to === link);
  await linkReads.hold(false);
  await drawn;
  await expect(page).toHaveURL(link);
  expect(await overlay.body.evaluate((shown, held) => shown === held, body)).toBe(true);
  expect(await overlay.scrollTop()).toBeCloseTo(300, 0);
  await expect(overlay.discuss).toBeFocused();
}

/** Enough notices after what is placed that the timeline, at its end, shows none of it. */
async function notices(projects: Projects, id: string): Promise<void> {
  for (let index = 0; index < 8; index += 1) {
    await projects.place(id, { kind: 'notice', title: `Notice ${index + 1}`, text: NOTICE });
  }
}

/** A link of this stage's to the project's `path`. */
const linkTo = (id: string, path: string) => `${new URL(process.env.FRONTEND_URL!).origin}${projectAddress(id)}/${path}`;

/** The timeline at its end, `item` out of view and its flash over. */
async function scrolledAway(timeline: TimelinePage, item: Locator): Promise<void> {
  await timeline.root.evaluate((feed) => feed.scrollTo({ top: feed.scrollHeight }));
  await expect(item).not.toBeInViewport();
  await expect(item).not.toHaveClass(/\bflash\b/);
}

/**
 * A project of the signed-in person's whose plan had a second task, removed since, and whose
 * timeline holds a decision, notices under it, and last a notice whose text links the decision,
 * quotes it, and links the plan's task and the removed one.
 */
async function pressable(projects: Projects, handle: string) {
  const id = await projects.makeWithSession({
    name: makeUnique('Pressed'),
    members: [handle],
    tasks: [
      { id: 't1', title: 'Pitch the tent', status: 'in_progress', notes: [] },
      { id: 't2', title: 'Cook', status: 'pending', notes: [] },
    ],
  });
  await projects.savePlan(id, { tasks: [{ id: 't1', title: 'Pitch the tent', status: 'in_progress', notes: [] }], notes: [] });
  const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
  await notices(projects, id);
  const { seq } = await projects.item(id, decision);
  const quote = `<quoted_item id="${decision}">Which tent?</quoted_item id="${decision}">`;
  const said = await projects.place(id, {
    kind: 'notice',
    title: 'Links',
    text: `Read ${linkTo(id, `items/${seq}`)} and ${quote}; then ${linkTo(id, 'plan/t1')}, not ${linkTo(id, 'plan/t2')}.\n`,
  });
  return { id, decision, said };
}

test.describe('A link of Pilot’s', () => {
  test('to an item, full or short, its words wrong or under inbox/, lands at the item, flashed, the bar then its full link in the entry’s place; another project’s lands in that project', async ({
    page,
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const before = await projects.makeWithSession({ name: makeUnique('Before'), members: [me.handle!] });
    const id = await projects.makeWithSession({ name: makeUnique('Shelter'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    await notices(projects, id);
    const { seq } = await projects.item(id, decision);
    const full = `${projectAddress(id)}/items/${seq}-which-tent`;
    await timeline.open(before);

    for (const path of [`items/${seq}`, `items/${seq}-a-wrong-slug`, `inbox/${seq}`, `items/${seq}-which-tent`]) {
      await timeline.openAtPath(`${projectAddress(id)}/${path}`);
      const item = timeline.item(decision);
      await expect(item.root).toHaveClass(/\bflash\b/);
      await expect.poll(() => timeline.topOf(item.root)).toBe(ITEM_MARGIN);
      await expect(page).toHaveURL(full);
    }
  });

  test('replaces the browser’s entry: Back from the item leaves for where its link was reached from', { tag: '@core' }, async ({ page, people, projects, timeline }) => {
    const me = await people.signIn();
    const before = await projects.makeWithSession({ name: makeUnique('Before'), members: [me.handle!] });
    const id = await projects.makeWithSession({ name: makeUnique('Shelter'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    const { seq } = await projects.item(id, decision);
    await timeline.open(before);

    await timeline.openAtPath(`${projectAddress(id)}/items/${seq}`);
    await expect(page).toHaveURL(`${projectAddress(id)}/items/${seq}-which-tent`);
    await expect(timeline.item(decision).root).toBeVisible();
    await page.goBack();
    await expect(page).toHaveURL(projectAddress(before));
  });

  test('of an item by its id lands as it did, the bar then its full link; a block’s link lands at the block, and a card’s block’s in its document at the block', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Block'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: TRIP });
    await notices(projects, id);
    const { seq } = await projects.item(id, decision);
    const card = (await projects.item(id, trip)).seq;

    await timeline.openAt(id, decision);
    const item = timeline.item(decision);
    await expect(item.root).toHaveClass(/\bflash\b/);
    await expect.poll(() => timeline.topOf(item.root)).toBe(ITEM_MARGIN);
    await expect(page).toHaveURL(`${projectAddress(id)}/items/${seq}-which-tent`);

    // The block's id is the longest part before a hyphen that names a block.
    await timeline.openAtPath(`${projectAddress(id)}/items/${seq}/blocks/D1-a-tent`);
    await expect(item.block.root).toHaveClass(/\bflash\b/);
    await expect.poll(() => timeline.topOf(item.block.root)).toBe(BLOCK_MARGIN);
    await expect(page).toHaveURL(await projects.linkAt(addressOf(id, decision, 'D1')));
    expect(await projects.linkAt(addressOf(id, decision, 'D1'))).toBe(`${projectAddress(id)}/items/${seq}-which-tent/blocks/D1-which-tent`);

    await timeline.openAtPath(`${projectAddress(id)}/items/${card}/blocks/A1`);
    const van = overlay.blockAt('A1').root;
    await expect(van).toHaveClass(/\bflash\b/);
    await expect(van).toBeInViewport();
    await expect(page).toHaveURL(`${projectAddress(id)}/items/${card}-the-trip/blocks/A1-book-the-van`);
  });

  test('to the project document lands as project-document did, the bar then its link; an attachment’s, by its path, opens its tab, and its address by id leaves its link in the bar', async ({
    page,
    people,
    projects,
    overlay,
    docTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Documents'), members: [me.handle!] });
    await projects.saveProjectDocument(id, 'draft', SLEEP);
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    const [notes] = await projects.attach(decision, [NOTES]);
    const { batch } = (await projects.item(id, decision)).attachments[0]!;
    const link = `${projectAddress(id)}/attachments/${batch}/tent-notes.md`;

    await page.goto(`${projectAddress(id)}/project-document`);
    await expect(overlay.title).toHaveText('Summer trip');
    await expect(page).toHaveURL(`${projectAddress(id)}/project`);
    await page.goto(`${projectAddress(id)}/project`);
    await expect(overlay.title).toHaveText('Summer trip');
    await expect(page).toHaveURL(`${projectAddress(id)}/project`);

    await page.goto(link);
    await expect(overlay.title).toHaveText('Tent notes');
    await expect(overlay.attachment.prose).toContainText('The dome is lighter.');
    await expect(docTabs.attachment(notes!).show).toHaveAttribute('aria-selected', 'true');
    await expect(page).toHaveURL(link);

    await docTabs.attachment(notes!).close.click();
    await page.goto(attachmentAddress(id, decision, notes!));
    await expect(overlay.title).toHaveText('Tent notes');
    await expect(page).toHaveURL(link);
    expect(await docTabs.keys()).toEqual(['project-document', `attachment ${notes}`]);
  });

  test('to an attachment opened from its item keeps its tab as the bar takes it: its body at its scroll, the focus in it', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    docTabs,
    linkReads,
  }) => {
    await setDesktopViewport(page, { width: 1280, height: 520 });
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Kept'), members: [me.handle!] });

    await keptAsTheBarTakesItsLink({ page, projects, timeline, overlay, linkReads }, id);
    await expect(docTabs.tabs).toHaveCount(1);
  });

  test('to an ask of the draft opens the Draft tab at it; past Create, the project document', async ({ page, people, projects, panel, overlay }) => {
    const me = await people.signIn();
    const { id, folder } = await projects.makeDraft({ members: [me.handle!] });
    await projects.saveProjectDocument(id, 'draft', SLEEP);
    const open = await projects.makeWithSession({ name: makeUnique('Created'), members: [me.handle!] });
    await projects.saveProjectDocument(open, 'draft', SLEEP);

    await page.goto(`/projects/${folder}/project/blocks/D1`);
    await expect(panel.draftTab).toHaveAttribute('aria-selected', 'true');
    await expect(panel.draftBlock('D1').root).toHaveClass(/\bflash\b/);
    await expect(page).toHaveURL(`/projects/${folder}/project/blocks/D1-where-do-we-sleep`);

    await page.goto(`${projectAddress(open)}/project/blocks/D1`);
    await expect(overlay.title).toHaveText('Summer trip');
    await expect(page).toHaveURL(`${projectAddress(open)}/project/blocks/D1-where-do-we-sleep`);
  });
});

test.describe('A link of Pilot’s into the plan', () => {
  test('to a plan task opens the plan’s popover at its step, flashed; to a step’s note, under its step, opened, at the middle; to the plan’s own note, the head’s notes at it; the bar then each’s full link', async ({
    page,
    people,
    projects,
    timeline,
    projectHead,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Plan'), members: [me.handle!], tasks: STEPS, notes: [note('n2', 'Weather')] });
    const step = projectHead.planStep('Step 25');

    await timeline.openAtPath(`${projectAddress(id)}/plan/t25`);
    await expect(projectHead.plan).toBeVisible();
    await expect(step.root).toHaveClass(/\bflash\b/);
    await expect(step.root).toBeInViewport({ ratio: 1 });
    await expect(projectHead.planStep('Step 1').root).not.toBeInViewport();
    await expect(page).toHaveURL(`${projectAddress(id)}/plan/t25-step-25`);

    await timeline.openAtPath(`${projectAddress(id)}/plan/notes/n1-a-wrong-slug`);
    const pegs = step.notes.getByTestId('project.plan.step.notes.note');
    await expect(pegs).toHaveClass(/\bflash\b/);
    expect(Math.abs(await underMiddle(projectHead.planBody, pegs))).toBeLessThanOrEqual(1);
    await expect(step.notesButton).toHaveAttribute('aria-expanded', 'true');
    await expect(step.notes.getByTestId('project.plan.step.notes.note.summary')).toHaveText('Pegs');
    await expect(page).toHaveURL(`${projectAddress(id)}/plan/notes/n1-pegs`);

    await timeline.openAtPath(`${projectAddress(id)}/plan/notes/n2`);
    await expect(projectHead.notes).toBeVisible();
    await expect(projectHead.plan).toHaveCount(0);
    await expect(projectHead.notes.getByTestId('project.notes.list.note')).toHaveClass(/\bflash\b/);
    await expect(page).toHaveURL(`${projectAddress(id)}/plan/notes/n2-weather`);
  });

  test('to a removed task or a struck note opens the plan with a toast in the destructive colour that it is gone; one to an ask the draft dropped opens the draft; one naming nothing says so, by its link or by an item’s id; each left in the bar', async ({
    page,
    people,
    projects,
    timeline,
    projectHead,
    panel,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({
      name: makeUnique('Gone'),
      members: [me.handle!],
      tasks: [
        { id: 't1', title: 'Pitch the tent', status: 'done', notes: [] },
        { id: 't2', title: 'Cook', status: 'in_progress', notes: [note('n1', 'Pegs')] },
      ],
    });
    await projects.savePlan(id, { tasks: [{ id: 't2', title: 'Cook', status: 'in_progress', notes: [] }], notes: [] });
    const { id: draft, folder } = await projects.makeDraft({ members: [me.handle!] });
    await projects.saveProjectDocument(draft, 'draft', SLEEP);
    await projects.saveProjectDocument(draft, 'draft', '# Summer trip\n\nA week by the lake.\n');
    const toast = page.getByTestId('app-shell.toast.item');
    const says = async (words: string) => {
      await expect(toast).toHaveText(new RegExp(words));
      await expect(toast).toHaveAttribute('data-toast-type', 'error');
    };

    for (const [path, words] of [
      ['plan/t1-pitch-the-tent', 'That task is no longer in the plan'],
      ['plan/notes/n1', 'That note is gone: it was struck from the plan'],
      ['plan/t9', 'That task is no longer in the plan'],
    ]) {
      await timeline.openAtPath(`${projectAddress(id)}/${path}`);
      await expect(projectHead.plan).toBeVisible();
      await says(words!);
      await expect(projectHead.planSteps).toHaveText(['Cook']);
      await expect(page).toHaveURL(`${projectAddress(id)}/${path}`);
    }

    for (const path of ['items/99', `items/${crypto.randomUUID()}`]) {
      await timeline.openAtPath(`${projectAddress(id)}/${path}`);
      await says('That item is not on the project’s timeline');
      await expect(projectHead.plan).toHaveCount(0);
      await expect(page).toHaveURL(`${projectAddress(id)}/${path}`);
    }

    await page.goto(`/projects/${folder}/project/blocks/D1-where-do-we-sleep`);
    await expect(panel.draftTab).toHaveAttribute('aria-selected', 'true');
    await says('That block is no longer in its document');
    await expect(page).toHaveURL(`/projects/${folder}/project/blocks/D1-where-do-we-sleep`);
  });

  test('followed again once the task it names is removed opens the plan with the toast that it is gone, as its reference is drawn as a broken link by its title', async ({
    page,
    people,
    projects,
    timeline,
    projectHead,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({
      name: makeUnique('Again'),
      members: [me.handle!],
      tasks: [
        { id: 't1', title: 'Pitch the tent', status: 'in_progress', notes: [] },
        { id: 't2', title: 'Cook', status: 'pending', notes: [] },
      ],
    });
    const said = await projects.place(id, { kind: 'notice', title: 'First', text: `Start with ${new URL(process.env.FRONTEND_URL!).origin}${projectAddress(id)}/plan/t1-pitch-the-tent.\n` });
    await timeline.open(id);
    await deploymentSse.ensureConnected();
    const reference = timeline.item(said).text.getByTestId('reference');
    await expect(reference).toHaveText('Pitch the tent');

    await reference.click();
    await expect(projectHead.planStep('Pitch the tent').root).toHaveClass(/\bflash\b/);
    await expect(page).toHaveURL(`${projectAddress(id)}/plan/t1-pitch-the-tent`);
    await page.keyboard.press('Escape');
    await expect(projectHead.plan).toHaveCount(0);

    await projects.savePlan(id, { tasks: [{ id: 't2', title: 'Cook', status: 'in_progress', notes: [] }], notes: [] });
    // Where the store's sync tells the pages of a plan's save, the testing save tells them nothing: an item's birth does.
    await projects.place(id, { kind: 'notice', title: 'Later', text: NOTICE });
    await expect(reference).toHaveAttribute('data-broken', 'true');
    await expect(reference).toHaveAttribute('data-named', 'false');
    await expect(reference).toHaveText('Pitch the tent');
    await reference.click();
    await expect(projectHead.plan).toBeVisible();
    const toast = page.getByTestId('app-shell.toast.item');
    await expect(toast).toHaveText(/That task is no longer in the plan/);
    await expect(toast).toHaveAttribute('data-toast-type', 'error');
    await expect(projectHead.planSteps).toHaveText(['Cook']);
  });
});

test.describe('A press on a link of Pilot’s', () => {
  test('pressed again lands again: the timeline at the item, flashed, and so a quote’s chip, the bar’s rewrite to the link landing nothing again; the plan at its step; the toast that a task is gone', async ({
    page,
    people,
    projects,
    timeline,
    projectHead,
    linkReads,
  }) => {
    const me = await people.signIn();
    const { id, decision, said } = await pressable(projects, me.handle!);
    const link = await projects.linkAt(addressOf(id, decision));
    await timeline.open(id);
    const text = timeline.item(said).text;
    const references = text.getByTestId('reference');
    await expect(references).toHaveText(['Which tent?', 'Pitch the tent', 'Cook']);
    const item = timeline.item(decision);

    for (let press = 0; press < 2; press += 1) {
      if (press > 0) await scrolledAway(timeline, item.root);
      await references.first().click();
      await expect(item.root).toHaveClass(/\bflash\b/);
      await expect.poll(() => timeline.topOf(item.root)).toBe(ITEM_MARGIN);
      await expect(page).toHaveURL(link);
    }

    // A quote's chip goes to the item's address by its id, which lands at once; the bar's rewrite
    // to the item's link after it lands nothing again.
    await scrolledAway(timeline, item.root);
    await linkReads.hold();
    await text.getByTestId('chat.quote').click();
    await expect(item.root).toHaveClass(/\bflash\b/);
    await expect.poll(() => timeline.topOf(item.root)).toBe(ITEM_MARGIN);
    await expect(page).toHaveURL(addressOf(id, decision));
    await scrolledAway(timeline, item.root);
    const drawn = waitTestEvent<RouteTestEvent>(page, 'route', (event) => event.to === link);
    await linkReads.hold(false);
    await drawn;
    await expect(page).toHaveURL(link);
    await expect(item.root).not.toBeInViewport();
    await expect(item.root).not.toHaveClass(/\bflash\b/);

    const step = projectHead.planStep('Pitch the tent');
    for (let press = 0; press < 2; press += 1) {
      await references.nth(1).click();
      await expect(projectHead.plan).toBeVisible();
      await expect(step.root).toHaveClass(/\bflash\b/);
      await page.keyboard.press('Escape');
      await expect(projectHead.plan).toHaveCount(0);
    }

    const toast = page.getByTestId('app-shell.toast.item');
    for (let press = 0; press < 2; press += 1) {
      await references.nth(2).click();
      await expect(projectHead.plan).toBeVisible();
      await expect(toast).toHaveText(/That task is no longer in the plan/);
      // Esc closes the plan and the toast alike.
      await page.keyboard.press('Escape');
      await expect(projectHead.plan).toHaveCount(0);
      await expect(toast).toHaveCount(0);
    }
  });

  test('to a step’s note opens its step among those standing open, which a press then closes as any other, and pressed again opens it again', async ({
    people,
    projects,
    timeline,
    projectHead,
  }) => {
    const me = await people.signIn();
    const tasks = STEPS.map((step, index) => (index === 0 ? { ...step, notes: [note('n0', 'Stove')] } : step));
    const id = await projects.makeWithSession({ name: makeUnique('Among'), members: [me.handle!], tasks });
    const said = await projects.place(id, { kind: 'notice', title: 'Links', text: `Mind ${linkTo(id, 'plan/notes/n1')}.\n` });
    await timeline.open(id);
    const [first, noted] = ['Step 1', 'Step 25'].map((title) => projectHead.planStep(title));
    await projectHead.step.click();
    await first.root.click();
    await expect(first.notes).toBeVisible();
    await projectHead.step.click();
    await expect(projectHead.plan).toHaveCount(0);

    const reference = timeline.item(said).text.getByTestId('reference');
    await expect(reference).toHaveText('Pegs');
    const pegs = noted.notes.getByTestId('project.plan.step.notes.note');
    for (let press = 0; press < 2; press += 1) {
      await reference.click();
      await expect(pegs).toHaveClass(/\bflash\b/);
      expect(Math.abs(await underMiddle(projectHead.planBody, pegs))).toBeLessThanOrEqual(1);
      await expect(first.notes).toBeVisible();
      await noted.root.click({ position: { x: 3, y: 3 } });
      await expect(noted.notes).toHaveCount(0);
      await expect(first.notes).toBeVisible();
      await projectHead.step.click();
      await expect(projectHead.plan).toHaveCount(0);
    }
  });

  test('pressed again lands again on a block of a document shown in its tab, and on an ask of the draft in the Draft tab', async ({
    page,
    people,
    projects,
    overlay,
    panel,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Pressed'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: TRIP });
    const { seq } = await projects.item(id, trip);
    await projects.save(trip, `${TRIP}\nPack as ${linkTo(id, `items/${seq}/blocks/A2`)} asks.\n`);
    const { id: draft, folder } = await projects.makeDraft({ members: [me.handle!] });
    await projects.saveProjectDocument(draft, 'draft', `${SLEEP}\nAs ${new URL(process.env.FRONTEND_URL!).origin}/projects/${folder}/project/blocks/D1 asks.\n`);

    await overlay.open(id, trip);
    const stove = overlay.blockAt('A2').root;
    const block = await projects.linkAt(addressOf(id, trip, 'A2'));
    for (let press = 0; press < 2; press += 1) {
      await overlay.body.getByTestId('reference').click();
      await expect(stove).toHaveClass(/\bflash\b/);
      await expect(page).toHaveURL(block);
      await expect(stove).not.toHaveClass(/\bflash\b/);
    }

    await page.goto(`/projects/${folder}`);
    await panel.draftTab.click();
    const ask = panel.draftBlock('D1').root;
    for (let press = 0; press < 2; press += 1) {
      await panel.body.getByTestId('reference').click();
      await expect(ask).toHaveClass(/\bflash\b/);
      await expect(page).toHaveURL(`/projects/${folder}/project/blocks/D1-where-do-we-sleep`);
      await expect(ask).not.toHaveClass(/\bflash\b/);
    }
  });
});

test.describe('A link of Pilot’s on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('to an item opens the Timeline tab at the item, the bar then its full link; an attachment’s opens its view', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Phone'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    const [notes] = await projects.attach(decision, [NOTES]);
    await notices(projects, id);
    const { seq, attachments } = await projects.item(id, decision);

    await timeline.openAtPath(`${projectAddress(id)}/items/${seq}`);
    const item = timeline.item(decision);
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await expect(overlay.root).toHaveCount(0);
    await expect(item.root).toHaveClass(/\bflash\b/);
    await expect.poll(async () => Math.abs((await timeline.topOf(item.root)) - ITEM_MARGIN * PHONE_ZOOM)).toBeLessThanOrEqual(1);
    await expect(page).toHaveURL(`${projectAddress(id)}/items/${seq}-which-tent`);

    const link = `${projectAddress(id)}/attachments/${attachments[0]!.batch}/tent-notes.md`;
    await page.goto(link);
    await expect(overlay.title).toHaveText('Tent notes');
    await expect(overlay.attachment.prose).toContainText('The dome is lighter.');
    await expect(page).toHaveURL(link);
    expect(notes).toBe(attachments[0]!.id);
  });

  test('to an attachment opened from its item keeps its view as the bar takes it: its body at its scroll, the focus in it', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    linkReads,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Kept'), members: [me.handle!] });

    await keptAsTheBarTakesItsLink({ page, projects, timeline, overlay, linkReads }, id);
  });

  test('to a plan task opens the Plan tab at its step, flashed; to a step’s note, under its step, opened, at the middle; to the plan’s own note, the head’s notes; to a removed task, the Plan tab with the toast', async ({
    page,
    people,
    projects,
    timeline,
    projectHead,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Phone plan'), members: [me.handle!], tasks: STEPS, notes: [note('n2', 'Weather')] });
    await projects.savePlan(id, { tasks: STEPS.slice(1), notes: [note('n2', 'Weather')] });

    await timeline.openAtPath(`${projectAddress(id)}/plan/t25`);
    await expect(phoneTabs.tab('plan')).toHaveAttribute('aria-selected', 'true');
    const step = phoneTabs.planStep('Step 25');
    await expect(step.root).toHaveClass(/\bflash\b/);
    await expect(step.root).toBeInViewport({ ratio: 1 });
    await expect(page).toHaveURL(`${projectAddress(id)}/plan/t25-step-25`);

    await timeline.openAtPath(`${projectAddress(id)}/plan/notes/n1`);
    const pegs = step.notes.getByTestId('project.plan.step.notes.note');
    await expect(pegs).toHaveClass(/\bflash\b/);
    expect(Math.abs(await underMiddle(phoneTabs.plan.root, pegs))).toBeLessThanOrEqual(1);

    await timeline.openAtPath(`${projectAddress(id)}/plan/notes/n2`);
    await expect(projectHead.notes.getByTestId('project.notes.list.note')).toHaveClass(/\bflash\b/);
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');

    await timeline.openAtPath(`${projectAddress(id)}/plan/t1`);
    await expect(phoneTabs.tab('plan')).toHaveAttribute('aria-selected', 'true');
    await expect(page.getByTestId('app-shell.toast.item')).toHaveText(/That task is no longer in the plan/);
    await expect(page).toHaveURL(`${projectAddress(id)}/plan/t1`);
  });
  test('pressed again lands again: the Timeline at the item, the Plan tab at its step, a block of a document in its view', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const { id, decision, said } = await pressable(projects, me.handle!);
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: TRIP });
    const { seq } = await projects.item(id, trip);
    await projects.save(trip, `${TRIP}\nPack as ${linkTo(id, `items/${seq}/blocks/A2`)} asks.\n`);
    const link = await projects.linkAt(addressOf(id, decision));
    await timeline.open(id);
    const references = timeline.item(said).text.getByTestId('reference');
    await expect(references).toHaveText(['Which tent?', 'Pitch the tent', 'Cook']);
    const item = timeline.item(decision);

    for (let press = 0; press < 2; press += 1) {
      if (press > 0) await scrolledAway(timeline, item.root);
      await references.first().tap();
      await expect(item.root).toHaveClass(/\bflash\b/);
      await expect.poll(async () => Math.abs((await timeline.topOf(item.root)) - ITEM_MARGIN * PHONE_ZOOM)).toBeLessThanOrEqual(1);
      await expect(page).toHaveURL(link);
    }

    const step = phoneTabs.planStep('Pitch the tent');
    for (let press = 0; press < 2; press += 1) {
      await references.nth(1).tap();
      await expect(phoneTabs.tab('plan')).toHaveAttribute('aria-selected', 'true');
      await expect(step.root).toHaveClass(/\bflash\b/);
      await phoneTabs.tab('timeline').tap();
      await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    }

    await timeline.item(trip).card.open.tap();
    const stove = overlay.blockAt('A2').root;
    await expect(stove).toBeVisible();
    for (let press = 0; press < 2; press += 1) {
      await overlay.body.getByTestId('reference').tap();
      await expect(stove).toHaveClass(/\bflash\b/);
      await expect(page).toHaveURL(await projects.linkAt(addressOf(id, trip, 'A2')));
      await expect(stove).not.toHaveClass(/\bflash\b/);
    }
  });
});
