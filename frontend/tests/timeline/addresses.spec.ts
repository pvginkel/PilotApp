/**
 * A URL per item and block (F97): an item's address under its project's, a block's under its
 * item's, by their ids. Opening one scrolls the timeline to it and flashes it: a block's goes to
 * the block, a confirmation's to its card's row, and a done item's to its line; an address the
 * timeline draws nothing for leaves it at its end. A jump lands where reading starts: an item's
 * top at the top of the view, whatever its height; a block's own section's heading where it has
 * one, else the block's top; the flash on the block or the item. One opened in the app, as a chat's quote chip
 * opens it, on a timeline read before its item came, waits for the read that draws the item. Off a
 * phone the project's own row leaves an item's address in its entry's place, as every move within
 * a project does, the timeline where it stands, so that Back leaves the project (P-225).
 */

import { randomUUID } from 'node:crypto';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { slowNetwork } from '../support/network';
import { BLOCK_MARGIN, ITEM_MARGIN } from '../support/landing';
import { addressOf } from '../support/page-objects/timeline-page';
import { projectAddress, type Projects } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

// An invented line in `claude`'s shape (backend/tests/fixtures/raw/), naming its conversation.
const CONVERSATION = '6a1d3f9e-2c4b-4e7a-8f05-b3c9d2e1a746';
const text = (id: string, words: string) =>
  JSON.stringify({
    type: 'assistant',
    message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] },
    parent_tool_use_id: null,
    session_id: CONVERSATION,
  });

const DECISION = 'Which tent for the trip?\n\n```decision id=D1\noptions:\n  - Dome: up in five minutes\n  - Tunnel\n```\n';
const CONFIRMATION = 'The tag is cut.\n\n```decision id=C1\ntype: confirmation\nproposal: Push the release\nbecause: auto-pilot-off\n```\n';
const QUESTION = '```question id=Q1\n```\n';
const NOTICE = 'A notice that takes\n\na few lines\n\nof the timeline.\n';
const PARAGRAPHS = Array.from({ length: 30 }, (_, index) => `Paragraph ${index + 1} of the trip.`).join('\n\n');
/** A one-ask item taller than the view, its ask at its end. */
const TALL = `${PARAGRAPHS}\n\n${DECISION}`;
/** An ask under a heading of its own, after words outside every section. */
const HEADED = `We leave on Friday.\n\n## Which tent?\n\nThe forecast says rain all weekend.\n\n${DECISION}`;

/** Enough notices after what is placed that the timeline, at its end, shows none of it. */
async function notices(projects: Projects, id: string): Promise<void> {
  for (let index = 0; index < 8; index += 1) {
    await projects.place(id, { kind: 'notice', title: `Notice ${index + 1}`, text: NOTICE });
  }
}

test.describe('An item’s address', () => {
  test('opens its project’s timeline at the item, flashed, the tab current, and the timeline stays there as items arrive', async ({
    page,
    people,
    projectList,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Address');
    const id = await projects.makeWithSession({ name, members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    await notices(projects, id);

    await timeline.openAt(id, decision);
    const item = timeline.item(decision);
    await expect(item.root).toHaveClass(/\bflash\b/);
    await expect(item.root).toBeInViewport();
    await expect.poll(() => timeline.topOf(item.root)).toBe(ITEM_MARGIN);
    await expect(item.root).not.toHaveClass(/\bflash\b/);
    await expect.poll(() => timeline.fromEnd()).toBeGreaterThan(100);
    await expect(page).toHaveURL(await projects.linkAt(addressOf(id, decision)));
    await expect(projectList.tab(name)).toHaveAttribute('aria-current', 'page');
    await expect(item.block.root).not.toHaveClass(/\bflash\b/);

    const arrived = await projects.place(id, { kind: 'notice', title: 'Arrived', text: NOTICE });
    await timeline.refocus();
    await expect(timeline.item(arrived).root).toBeAttached();
    await expect(item.root).toBeInViewport();
    expect(await timeline.topOf(item.root)).toBe(ITEM_MARGIN);
    expect(await timeline.fromEnd()).toBeGreaterThan(100);
  });

  test('of an item taller than the view puts its top at the top of the view, not its middle', { tag: '@core' }, async ({ page, people, projects, timeline }) => {
    await setDesktopViewport(page, { width: 1280, height: 520 });
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Tall'), members: [me.handle!] });
    const tall = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: TALL });
    await notices(projects, id);

    await timeline.openAt(id, tall);
    const item = timeline.item(tall);
    await expect(item.root).toHaveClass(/\bflash\b/);
    await expect.poll(() => timeline.topOf(item.root)).toBe(ITEM_MARGIN);
    const [feed, box] = await Promise.all([timeline.root.boundingBox(), item.root.boundingBox()]);
    expect(box!.height).toBeGreaterThan(feed!.height);
    await expect(item.block.root).not.toBeInViewport();
  });

  test('is left by its project’s own row in its entry’s place, the timeline where it stands, so that Back leaves the project; opened again with the timeline on screen, from a chat’s quote chip, it goes to the item again', async ({
    page,
    people,
    projectList,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Back');
    const id = await projects.makeWithSession({ name, members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    await notices(projects, id);
    await page.goto('/profile');
    await timeline.openAt(id, decision);
    const item = timeline.item(decision);
    await expect(item.root).toBeInViewport();
    await expect(item.root).not.toHaveClass(/\bflash\b/);
    const { session } = await chats.start(id, 'Which one was it?');
    await expect(chat.messageTexts).toHaveText(['Which one was it?']);
    await controller.play(chats.store, session, [text('again', `See <quoted_item id="${decision}">Which tent?</quoted_item id="${decision}">.`)]);
    const chip = chat.texts.getByTestId('chat.quote');
    await expect(chip).toHaveText('Which tent?');
    const entries = await page.evaluate(() => history.length);

    // The project's own address keeps the timeline where it stands.
    await projectList.tab(name).click();
    await expect(page).toHaveURL(projectAddress(id));
    await expect(item.root).toBeInViewport();
    await timeline.root.evaluate((feed) => feed.scrollTo({ top: feed.scrollHeight }));
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);
    await expect(item.root).not.toBeInViewport();

    await chip.click();
    await expect(page).toHaveURL(await projects.linkAt(addressOf(id, decision)));
    await expect(item.root).toHaveClass(/\bflash\b/);
    await expect(item.root).toBeInViewport();
    await expect.poll(() => timeline.topOf(item.root)).toBe(ITEM_MARGIN);

    // Neither move added an entry: Back is the page the project was opened from.
    await projectList.tab(name).click();
    await expect(page).toHaveURL(projectAddress(id));
    expect(await page.evaluate(() => history.length)).toBe(entries);
    await page.goBack();
    await expect(page).toHaveURL('/profile');
  });

  test('of the opening goes to the opening and flashes its words', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Opening'), members: [me.handle!] });
    await notices(projects, id);
    const opening = (await projects.timeline(id)).items.find((item) => item.kind === 'opening')!;

    await timeline.openAt(id, opening.id);
    await expect(timeline.opening).toHaveClass(/\bflash\b/);
    await expect(timeline.opening).toBeInViewport();
    await expect.poll(() => timeline.topOf(timeline.opening)).toBe(ITEM_MARGIN);
    await expect(timeline.opening).not.toHaveClass(/\bflash\b/);
  });

  test('opened from a chat’s quote chip on a timeline read before the item came, waits for the read that draws it, then goes to it', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Late'), members: [me.handle!] });
    await notices(projects, id);
    await timeline.open(id);
    const { session } = await chats.start(id, 'What came in?');
    await expect(chat.messageTexts).toHaveText(['What came in?']);

    // Every read the page sends now takes five seconds; the chat's records come on its stream.
    const restore = await slowNetwork(page, 5_000);
    const late = await projects.place(id, { kind: 'notice', title: 'Late', text: 'It came late.\n' });
    await notices(projects, id);
    await controller.play(chats.store, session, [text('late', `See <quoted_item id="${late}">Late</quoted_item id="${late}">.`)]);
    const chip = chat.texts.getByTestId('chat.quote');
    await expect(chip).toHaveText('Late');
    await expect(timeline.item(late).root).toHaveCount(0);

    await chip.click();
    const item = timeline.item(late);
    await expect(item.root).toBeAttached({ timeout: 20_000 });
    await expect(item.root).toBeInViewport();
    await expect.poll(() => timeline.topOf(item.root)).toBe(ITEM_MARGIN);
    expect(await timeline.fromEnd()).toBeGreaterThan(100);
    // The bar holds the item's link once the read of what its address names is in.
    await expect(page).toHaveURL(await projects.linkAt(addressOf(id, late)), { timeout: 20_000 });
    await restore();
  });

  test('that the timeline draws nothing for leaves it at its end', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Nowhere'), members: [me.handle!] });
    await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    await notices(projects, id);

    await timeline.openAt(id, randomUUID());
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);
    await expect(timeline.root.locator('.fresh, .flash')).toHaveCount(0);
  });
});

test.describe('A block’s address', () => {
  test('goes to the block, its top at the top of the view where it has no section of its own, and flashes it, not its item', async ({
    page,
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Block'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    await notices(projects, id);

    await timeline.openAt(id, decision, 'D1');
    const item = timeline.item(decision);
    await expect(item.block.root).toHaveClass(/\bflash\b/);
    await expect(item.block.root).toBeInViewport();
    await expect.poll(() => timeline.topOf(item.block.root)).toBe(BLOCK_MARGIN);
    await expect(item.root).not.toHaveClass(/\bflash\b/);
    await expect(item.block.root).not.toHaveClass(/\bflash\b/);
    await expect(page).toHaveURL(await projects.linkAt(addressOf(id, decision, 'D1')));
    expect(await timeline.fromEnd()).toBeGreaterThan(100);
  });

  test('with a section of its own puts the section’s heading at the top of the view, and flashes the block: in a document and in a one-ask item', async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Heading'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: HEADED });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which one?', text: HEADED });
    await notices(projects, id);

    for (const placed of [trip, decision]) {
      await timeline.openAt(id, placed, 'D1');
      const item = timeline.item(placed);
      const block = item.blockAt('D1').root;
      await expect(block).toHaveClass(/\bflash\b/);
      await expect.poll(() => timeline.topOf(item.root.getByRole('heading', { name: 'Which tent?' }))).toBe(BLOCK_MARGIN);
      await expect(item.root).not.toHaveClass(/\bflash\b/);
      await expect(block).not.toHaveClass(/\bflash\b/);
    }
  });

  test('of a confirmation goes to its card’s block', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Confirm'), members: [me.handle!] });
    const confirmation = await projects.place(id, { kind: 'confirmation', title: 'Push it?', text: CONFIRMATION });
    await notices(projects, id);

    await timeline.openAt(id, confirmation, 'C1');
    const { block, confirm, root } = timeline.item(confirmation);
    await expect(block.root).toHaveAttribute('data-block-id', 'C1');
    await expect(block.root).toHaveClass(/\bflash\b/);
    await expect(confirm.yes).toBeInViewport();
    await expect.poll(() => timeline.topOf(block.root)).toBe(BLOCK_MARGIN);
    await expect(root).not.toHaveClass(/\bflash\b/);
    await expect(block.root).not.toHaveClass(/\bflash\b/);
  });

  test('goes to its item where the timeline draws no such block: a done item’s line, a block the item lacks', async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Line'), members: [me.handle!] });
    const question = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    await notices(projects, id);
    await projects.answer(question, 'Q1', 'The quiet one');

    await timeline.openAt(id, question, 'Q1');
    const line = timeline.item(question);
    await expect(line.line).toBeVisible();
    await expect(line.root).toHaveClass(/\bflash\b/);
    await expect(line.root).toBeInViewport();
    await expect.poll(() => timeline.topOf(line.root)).toBe(ITEM_MARGIN);

    await timeline.openAt(id, decision, 'D9');
    const item = timeline.item(decision);
    await expect(item.root).toHaveClass(/\bflash\b/);
    await expect(item.root).toBeInViewport();
    await expect.poll(() => timeline.topOf(item.root)).toBe(ITEM_MARGIN);
    await expect(item.block.root).not.toHaveClass(/\bflash\b/);
  });
});
