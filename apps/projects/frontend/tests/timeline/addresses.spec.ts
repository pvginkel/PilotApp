/**
 * A URL per item and block (F97): an item's address under its project's, by its id. Opening one
 * scrolls the timeline to it and flashes it; where each kind of item's and block's lands is
 * src/components/timeline/timeline-landing.browser.test.tsx's. One opened in the app, as a chat's
 * quote chip opens it, on a timeline read before its item came, waits for the read that draws the
 * item. Off a phone the project's own row leaves an item's address in its entry's place, as every
 * move within a project does, the timeline where it stands, so that Back leaves the project (P-225).
 */

import { test, expect } from '../support/fixtures';
import { endFlash, expectNoFlash, holdFlashes } from '../support/flash';
import { makeUnique } from '../support/helpers';
import { historyLength } from '../support/history';
import { PageFetches, slowNetwork } from '../support/network';
import { ITEM_MARGIN } from '../support/landing';
import { addressOf } from '../support/page-objects/timeline-page';
import { projectAddress, type Projects } from '../support/projects';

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
const NOTICE = 'A notice that takes\n\na few lines\n\nof the timeline.\n';

/** Enough notices after what is placed that the timeline, at its end, shows none of it. */
async function notices(projects: Projects, id: string): Promise<void> {
  for (let index = 0; index < 8; index += 1) {
    await projects.place(id, { kind: 'notice', title: `Notice ${index + 1}`, text: NOTICE });
  }
}

test.describe('An item’s address', () => {
  test('opens its project’s timeline at the item, flashed, the tab current, and the timeline stays there as items arrive', { tag: ['@core', '@flow'] }, async ({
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

    const letFlashesEnd = await holdFlashes(page);
    await timeline.openAt(id, decision);
    const item = timeline.item(decision);
    await expect(item.root).toHaveClass(/\bflash\b/);
    await expect(item.root).toBeInViewport();
    await expect.poll(() => timeline.topOf(item.root)).toBe(ITEM_MARGIN);
    await expectNoFlash(item.block.root);
    await letFlashesEnd();
    await expect(item.root).not.toHaveClass(/\bflash\b/);
    await expect.poll(() => timeline.fromEnd()).toBeGreaterThan(100);
    await expect(page).toHaveURL(await projects.linkAt(addressOf(id, decision)));
    await expect(projectList.tab(name)).toHaveAttribute('aria-current', 'page');

    const arrived = await projects.place(id, { kind: 'notice', title: 'Arrived', text: NOTICE });
    await timeline.refocus();
    await expect(timeline.item(arrived).root).toBeAttached();
    await expect(item.root).toBeInViewport();
    expect(await timeline.topOf(item.root)).toBe(ITEM_MARGIN);
    expect(await timeline.fromEnd()).toBeGreaterThan(100);
  });

  test('is left by its project’s own row in its entry’s place, the timeline where it stands, so that Back leaves the project; opened again with the timeline on screen, from a chat’s quote chip, it goes to the item again', { tag: '@flow' }, async ({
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
    await page.goto('/projects/draft-new');
    await holdFlashes(page);
    await timeline.openAt(id, decision);
    const item = timeline.item(decision);
    await expect(item.root).toBeInViewport();
    await endFlash(item.root);
    const { session } = await chats.start(id, 'Which one was it?');
    await expect(chat.messageTexts).toHaveText(['Which one was it?']);
    await controller.play(chats.store, session, [text('again', `See <quoted_item id="${decision}">Which tent?</quoted_item id="${decision}">.`)]);
    const chip = chat.texts.getByTestId('chat.quote');
    await expect(chip).toHaveText('Which tent?');
    const entries = await historyLength(page);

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
    expect(await historyLength(page)).toBe(entries);
    await page.goBack();
    await expect(page).toHaveURL('/projects/draft-new');
  });

  test('opened from a chat’s quote chip on a timeline read before the item came, waits for the read that draws it, then goes to it', { tag: '@cache' }, async ({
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
    const fetches = new PageFetches(page);
    await timeline.open(id);
    const { session } = await chats.start(id, 'What came in?');
    await expect(chat.messageTexts).toHaveText(['What came in?']);

    // The reads of the page's opening and of the chat's start have landed, and those owed over them.
    await fetches.landed();
    await fetches.landed();

    // Every read the page sends now is held until the network's return; the chat's records come on its stream.
    const restore = await slowNetwork(page, 600_000);
    const asked = page.waitForRequest(`**/api/projects/ui/projects/${id}/timeline`);
    const late = await projects.place(id, { kind: 'notice', title: 'Late', text: 'It came late.\n' });
    await notices(projects, id);
    await asked;
    await controller.play(chats.store, session, [text('late', `See <quoted_item id="${late}">Late</quoted_item id="${late}">.`)]);
    const chip = chat.texts.getByTestId('chat.quote');
    await expect(chip).toHaveText('Late');
    await expect(timeline.item(late).root).toHaveCount(0);

    // By the keyboard: past eight seconds a read held brings the connection's tint over the page, which takes every click.
    await chip.press('Enter');
    const item = timeline.item(late);
    await expect(item.root).toHaveCount(0);
    await restore();
    await expect(item.root).toBeAttached();
    await expect(item.root).toBeInViewport();
    await expect.poll(() => timeline.topOf(item.root)).toBe(ITEM_MARGIN);
    expect(await timeline.fromEnd()).toBeGreaterThan(100);
    // The bar holds the item's link once the read of what its address names is in.
    await expect(page).toHaveURL(await projects.linkAt(addressOf(id, late)));
  });
});
