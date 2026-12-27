/**
 * A decision answered inline (F19): the option chosen, saved as given on its Send, the item's done
 * (F32.1); in an item of its own the choice kept in the browser until its Send, over a reload
 * (F32.3, F133), and the same block in the item's tab. Its rows, a proposal's one row, Other's
 * console, an answer of Pilot's and a deferral are
 * src/components/timeline/block-decision.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { documentAddress } from '../support/page-objects/overlay-page';
import type { Projects } from '../support/projects';
import type { components } from '@/lib/api/generated/types';

type Block = components['schemas']['TimelineSchema.1fdd8ae.BlockSchema'];
type BlockPart = components['schemas']['TimelineSchema.1fdd8ae.BlockPartSchema'];

const ASK = 'Which tent for the trip?';
const AFTER = 'We leave on Friday.';
const OPTIONS = 'options:\n  - Dome: up in five minutes\n  - Tunnel\n';
const DECISION = `${ASK}\n\n\`\`\`decision id=D1\n${OPTIONS}recommend: Dome\n\`\`\`\n\n${AFTER}\n`;

const UNSENT_KEY = 'pilot.unsent';

/** An item's one block as the API reads it. */
async function blockOf(projects: Projects, project: string, item: string): Promise<Block> {
  const found = (await projects.timeline(project)).items.find((each) => each.id === item)!;
  return (found.body!.find((part) => part.type === 'block') as BlockPart).block;
}

test.describe('A decision', () => {
  test('saves the option chosen as given on its Send, then reads as its done line', { tag: ['@core', '@wire'] }, async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Picked'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    await timeline.open(id);
    const item = timeline.item(decision);
    const { block } = item;

    await block.option('Tunnel').click();
    await block.answerSend.click();

    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.said).toHaveText('Tunnel');
    const answered = await blockOf(projects, id, decision);
    expect(answered).toMatchObject({ answer: 'Tunnel', note: null, via: 'app', by: { kind: 'person', handle: me.handle } });
  });
});

test.describe('A one-ask item’s Send', () => {
  test('finds its choice again after a reload, an option’s and Other’s with its words, its console open without the focus; Other’s cross gives back the option chosen before it', { tag: '@persist' }, async ({
    page,
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Reloaded'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    await timeline.open(id);
    const item = timeline.item(decision);
    const { block } = item;
    const kept = () => page.evaluate((key) => JSON.parse(localStorage.getItem(key) ?? '{}') as Record<string, unknown>, UNSENT_KEY);

    await block.option('Tunnel').click();
    await timeline.open(id);
    await expect(block.option('Tunnel')).toHaveAttribute('data-chosen', 'true');
    await expect(block.answerSend).toBeEnabled();

    // Other is a choice too, in the option's place while its console stands open.
    await block.other.click();
    await expect(block.field).toBeFocused();
    await expect(block.option('Tunnel')).toHaveAttribute('data-chosen', 'false');
    await expect(block.answerSend).toBeDisabled();
    await block.field.fill('The van');
    await expect(block.answerSend).toBeEnabled();
    expect(await kept()).toMatchObject({ [`${decision}/D1/other`]: 'The van', [`${decision}/D1/choice`]: { answer: 'Tunnel', typing: true } });

    await timeline.open(id);
    await expect(block.field).toHaveValue('The van');
    await expect(block.field).not.toBeFocused();
    await expect(block.answerSend).toBeEnabled();
    await block.cancel.click();
    await expect(block.console).toHaveCount(0);
    await expect(block.option('Tunnel')).toHaveAttribute('data-chosen', 'true');
    await expect(block.other.locator('.desc')).toHaveText('The van');
    await expect(block.other).toHaveAttribute('data-chosen', 'false');
    await expect(item.root).toHaveAttribute('data-state', 'open');

    await block.answerSend.click();
    await expect(item.said).toHaveText('Tunnel');
    expect(await kept()).not.toHaveProperty(`${decision}/D1/choice`);
    expect(await kept()).not.toHaveProperty(`${decision}/D1/other`);
  });

  test('is the block’s in the item’s tab too, which has no foot, and takes the choice made on the timeline', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('In its tab'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    await timeline.open(id);
    await timeline.item(decision).block.option('Tunnel').click();

    await overlay.open(id, decision);
    const block = overlay.blockAt('D1');
    await expect(overlay.foot).toHaveCount(0);
    await expect(block.option('Tunnel')).toHaveAttribute('data-chosen', 'true');
    await block.option('Dome').click();
    await expect(block.option('Dome')).toHaveAttribute('data-chosen', 'true');
    await expect(overlay.doneChip).toHaveCount(0);
    expect((await blockOf(projects, id, decision)).answer).toBeNull();

    await block.answerSend.click();
    await expect(overlay.done).toBeVisible();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, decision)));
    expect(await blockOf(projects, id, decision)).toMatchObject({ answer: 'Dome', by: { handle: me.handle } });
  });
});
