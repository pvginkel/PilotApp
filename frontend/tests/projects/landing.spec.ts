/**
 * One landing for every way in (F185.6): a link of Pilot's, full or short, lands where an item's
 * address lands — an item at the item, under `items/` or `inbox/` whichever folder its file is
 * in, its words read for nothing (F185.2); a block at the block, a card's in its document; the
 * project document; an ask of the draft in the Draft tab, past Create in the project document; an
 * attachment by its path in its tab, its view on a phone. Today's addresses, by id and
 * `project-document`, land as they did. The address bar then holds the thing's full, current link,
 * the browser's entry replaced, so that Back leaves for where the address was reached from. A link
 * to another project lands in that project.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { BLOCK_MARGIN, ITEM_MARGIN } from '../support/landing';
import { attachmentAddress, addressOf } from '../support/page-objects/timeline-page';
import { projectAddress, type AttachedFile, type Projects } from '../support/projects';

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
const PHONE = { width: 390, height: 844 };

/** Enough notices after what is placed that the timeline, at its end, shows none of it. */
async function notices(projects: Projects, id: string): Promise<void> {
  for (let index = 0; index < 8; index += 1) {
    await projects.place(id, { kind: 'notice', title: `Notice ${index + 1}`, text: NOTICE });
  }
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
      await expect(item.root).toHaveClass(/\bfresh\b/);
      await expect.poll(() => timeline.topOf(item.root)).toBe(ITEM_MARGIN);
      await expect(page).toHaveURL(full);
    }
  });

  test('replaces the browser’s entry: Back from the item leaves for where its link was reached from', async ({ page, people, projects, timeline }) => {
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
    await expect(item.root).toHaveClass(/\bfresh\b/);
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
    await expect(item.root).toHaveClass(/\bfresh\b/);
    await expect.poll(() => timeline.topOf(item.root)).toBe(ITEM_MARGIN);
    await expect(page).toHaveURL(`${projectAddress(id)}/items/${seq}-which-tent`);

    const link = `${projectAddress(id)}/attachments/${attachments[0]!.batch}/tent-notes.md`;
    await page.goto(link);
    await expect(overlay.title).toHaveText('Tent notes');
    await expect(overlay.attachment.prose).toContainText('The dome is lighter.');
    await expect(page).toHaveURL(link);
    expect(notes).toBe(attachments[0]!.id);
  });
});
