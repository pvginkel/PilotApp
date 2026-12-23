/**
 * An action answered inline (F21): a paste-back field and Done, no Other (F21.1, F17.3); or its
 * options as buttons and Other, which sends the field (F21.2); what was pasted back the note, in the
 * growing field kept in the browser until sent (F115, F110, F133); and its done line, Done or the
 * option with the paste-back as its note (F21.5); done, it reads closed, its answer alone, opening
 * on its chevron to its controls, standing and taking nothing (F31.2).
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { slowNetwork } from '../support/network';

const ASK = 'Plug the lamp in.';
const ACTION = `${ASK}\n\n\`\`\`action id=A1\n\`\`\`\n`;
const OPTIONS = "```action id=A1\noptions:\n  - Works\n  - Doesn't\n```\n";
const PILOTS = (answer: string) =>
  `\`\`\`action id=A1\noptions:\n  - Works\n  - Doesn't\nanswer: ${answer}\nby: agent\nat: 2026-10-20T09:00:00Z\n\`\`\`\n`;
const UNSENT_KEY = 'pilot.unsent';

test.describe('An action without options', () => {
  test('is a paste-back field and Done, no Other; Done saves what was pasted back, as typed, as its note', { tag: '@core' }, async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Action'), members: [me.handle!] });
    const action = await projects.place(id, { kind: 'action', title: 'Plug it in', text: ACTION });
    await timeline.open(id);
    const item = timeline.item(action);
    const { block } = item;

    await expect(item.kind).toHaveText('Action');
    await expect(item.text).toHaveText(ASK);
    await expect(block.paste).toHaveAttribute('placeholder', 'What to paste back, if anything');
    await expect(block.done).toHaveText('Done');
    await expect(block.done).toHaveClass(/\bbtn-primary\b/);
    await expect(block.other).toHaveCount(0);
    await expect(block.acts).toHaveCount(0);

    await block.paste.pressSequentially('Key stored');
    await block.paste.press('Enter');
    await block.paste.pressSequentially('under kv/camp');
    await block.done.click();
    await expect(item.root).toHaveAttribute('data-state', 'done');
    // A Done says only what was pasted back.
    await expect(item.said).toHaveText('Key stored under kv/camp');
    const marked = await projects.block(id, action);
    expect(marked).toMatchObject({ answer: null, note: 'Key stored\nunder kv/camp', by: { kind: 'person', handle: me.handle } });
    expect(marked.done).not.toBeNull();
  });

  test('is marked Done by Ctrl+Enter in its field, with no note when nothing was pasted back', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Bare'), members: [me.handle!] });
    const action = await projects.place(id, { kind: 'action', title: 'Plug it in', text: ACTION });
    await timeline.open(id);
    const item = timeline.item(action);

    await item.block.paste.press('Control+Enter');
    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.said).toHaveCount(0);
    expect((await projects.block(id, action)).note).toBeNull();
  });

  test('keeps its paste-back after a reload, until Done sends it', async ({ page, people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Kept'), members: [me.handle!] });
    const action = await projects.place(id, { kind: 'action', title: 'Plug it in', text: ACTION });
    await timeline.open(id);
    const item = timeline.item(action);
    const kept = () => page.evaluate((key) => JSON.parse(localStorage.getItem(key) ?? '{}') as Record<string, string>, UNSENT_KEY);

    await item.block.paste.fill('It hums');
    await timeline.open(id);
    await expect(item.block.paste).toHaveValue('It hums');
    await item.block.done.click();
    await expect(item.said).toHaveText('It hums');
    expect(await kept()).not.toHaveProperty(`${action}/A1/paste`);
  });

  test('reads Done in its block, not boxed, while Done saves, Done standing disabled under it, its icon the spinner', async ({ page, people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Saving'), members: [me.handle!] });
    const action = await projects.place(id, { kind: 'action', title: 'Plug it in', text: ACTION });
    await timeline.open(id);
    const item = timeline.item(action);
    const { block } = item;
    await expect(block.said).toHaveCount(0);

    const restore = await slowNetwork(page, 1_000);
    await block.done.click();
    const said = block.said.locator('.said');
    await expect(said).toHaveText('Done');
    // Read at once, while the write is on its way.
    expect(await said.getAttribute('class')).not.toMatch(/\bboxed\b/);
    await expect(block.done).toBeDisabled();
    await expect(block.done.locator('.lucide-loader-circle')).toBeVisible();
    await expect(block.done.locator('.lucide-check')).toHaveCount(0);
    await restore();

    await expect(item.root).toHaveAttribute('data-state', 'done');
  });
});

test.describe('An action with options', () => {
  test('is its options as plain buttons, then Other and Send, and no Done; an option only chooses, a soft button then, and Send saves it with the paste-back as its note', async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Options'), members: [me.handle!] });
    const action = await projects.place(id, { kind: 'action', title: 'Try the lamp', text: OPTIONS });
    await timeline.open(id);
    const item = timeline.item(action);
    const { block } = item;

    await expect(block.acts).toHaveText(['Works', "Doesn't"]);
    await expect(block.act('Works')).toHaveClass('btn');
    await expect(block.act("Doesn't")).toHaveClass('btn');
    await expect(block.other).toHaveText('Other…');
    await expect(block.done).toHaveCount(0);
    // The block's Send ends the buttons' row, at its right, and waits for a choice.
    await expect(block.answerSend.locator('svg')).toHaveClass(/\blucide-send\b/);
    await expect(block.answerSend).toBeDisabled();
    const row = (await block.root.locator('.item-actions').boundingBox())!;
    const send = (await block.answerSend.boundingBox())!;
    const other = (await block.other.boundingBox())!;
    expect(send.y).toBeCloseTo(other.y, 0);
    expect(send.x + send.width).toBeCloseTo(row.x + row.width, 0);

    await block.paste.fill('The light stays off');
    // Ctrl+Enter sends nothing while nothing is chosen.
    await block.paste.press('Control+Enter');
    await expect(item.root).toHaveAttribute('data-state', 'open');
    await block.act('Works').click();
    await expect(block.act('Works')).toHaveClass('btn btn-soft');
    // Another press moves the choice, and nothing of it is on the record.
    await block.act("Doesn't").click();
    await expect(block.act("Doesn't")).toHaveClass('btn btn-soft');
    await expect(block.act('Works')).toHaveClass('btn');
    await expect(block.paste).toHaveValue('The light stays off');
    await expect(item.root).toHaveAttribute('data-state', 'open');
    expect((await projects.block(id, action)).answer).toBeNull();
    await block.answerSend.click();
    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.said).toHaveText("Doesn't · The light stays off");
    expect(await projects.block(id, action)).toMatchObject({ answer: "Doesn't", note: 'The light stays off', by: { handle: me.handle } });
  });

  test('sends Other’s words as the answer and the paste-back as the note', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Other'), members: [me.handle!] });
    const action = await projects.place(id, { kind: 'action', title: 'Try the lamp', text: OPTIONS });
    await timeline.open(id);
    const item = timeline.item(action);
    const { block } = item;

    await block.paste.fill('flicker at 12:03');
    await block.other.click();
    await expect(block.other).toHaveCount(0);
    await expect(block.field).toBeFocused();
    await expect(block.field).toHaveAttribute('placeholder', 'Other: in your own words');
    // Other is a choice: its console has no Send of its own, and the block's waits for its words.
    await expect(block.send).toHaveCount(0);
    await expect(block.answerSend).toBeDisabled();
    await block.field.fill('Half works');
    await expect(block.answerSend).toBeEnabled();
    await block.field.press('Control+Enter');

    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.said).toHaveText('Half works · flicker at 12:03');
    expect(await projects.block(id, action)).toMatchObject({ answer: 'Half works', note: 'flicker at 12:03' });
  });

  test('closes Other’s console once its words are saved in a document of more than one ask', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Two asks'), members: [me.handle!] });
    const text = ['## Try the lamp\n', OPTIONS, '## Where do we pitch?\n', '```question id=Q1\n```\n'].join('\n');
    const trip = await projects.place(id, { kind: 'document', title: 'The evening', text });
    await timeline.open(id);
    const item = timeline.item(trip);
    const block = item.blockAt('A1');

    // In a document a press answers: the first option the primary, and the block has no Send.
    await expect(block.acts.first()).toHaveClass(/\bbtn-primary\b/);
    await expect(block.acts.last()).not.toHaveClass(/\bbtn-primary\b/);
    await expect(block.answerSend).toHaveCount(0);
    await block.other.click();
    await block.field.fill('Half works');
    await block.send.click();
    await expect(block.said.locator('.said')).toHaveText('Half works');
    await expect(block.other).toBeEnabled();
    await expect(block.console).toHaveCount(0);
    await expect(item.root).toHaveAttribute('data-state', 'open');
    expect((await projects.block(id, trip)).answer).toBe('Half works');
  });

  test('closes Other’s console as an option is pressed in a document of more than one ask, the words left in it answering nothing', async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Two asks option'), members: [me.handle!] });
    const text = ['## Try the lamp\n', OPTIONS, '## Where do we pitch?\n', '```question id=Q1\n```\n'].join('\n');
    const trip = await projects.place(id, { kind: 'document', title: 'The evening', text });
    await timeline.open(id);
    const block = timeline.item(trip).blockAt('A1');

    await block.other.click();
    await block.field.fill('Half works');
    await expect(block.console).toHaveCount(1);
    await block.acts.first().click();
    await expect(block.said.locator('.said')).toHaveText('Works');
    await expect(block.console).toHaveCount(0);
    await expect(block.other).toBeEnabled();
    expect((await projects.block(id, trip)).answer).toBe('Works');
  });

  test('closes Other’s console on Esc, keeping the paste-back and giving back the option chosen before it, after a reload too', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Esc'), members: [me.handle!] });
    const action = await projects.place(id, { kind: 'action', title: 'Try the lamp', text: OPTIONS });
    await timeline.open(id);
    const { block } = timeline.item(action);

    await block.paste.fill('flicker');
    await block.act('Works').click();
    await block.other.click();
    await expect(block.act('Works')).toHaveAttribute('data-chosen', 'false');
    await timeline.open(id);
    await expect(block.console).toBeVisible();
    await expect(block.field).not.toBeFocused();
    await block.field.press('Escape');
    await expect(block.console).toHaveCount(0);
    await expect(block.other).toBeVisible();
    await expect(block.paste).toHaveValue('flicker');
    await expect(block.act('Works')).toHaveClass('btn btn-soft');
    await expect(block.answerSend).toBeEnabled();
  });

  test('reads the option chosen in its block, not boxed, while it saves, sent by Ctrl+Enter in its paste-back', async ({ page, people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Picked'), members: [me.handle!] });
    const action = await projects.place(id, { kind: 'action', title: 'Try the lamp', text: OPTIONS });
    await timeline.open(id);
    const item = timeline.item(action);
    const { block } = item;

    await block.act('Works').click();
    const restore = await slowNetwork(page, 1_000);
    await block.paste.press('Control+Enter');
    const said = block.said.locator('.said');
    await expect(said).toHaveText('Works');
    // Read at once, while the write is on its way.
    expect(await said.getAttribute('class')).not.toMatch(/\bboxed\b/);
    await restore();

    await expect(item.said).toHaveText('Works');
  });

  test('reads Other’s words in its block, boxed, while they save', async ({ page, people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Worded'), members: [me.handle!] });
    const action = await projects.place(id, { kind: 'action', title: 'Try the lamp', text: OPTIONS });
    await timeline.open(id);
    const item = timeline.item(action);
    const { block } = item;

    await block.other.click();
    await block.field.fill('Half works');
    const restore = await slowNetwork(page, 1_000);
    await block.field.press('Control+Enter');
    const said = block.said.locator('.said');
    await expect(said).toHaveText('Half works');
    await expect(said).toHaveClass(/\bboxed\b/);
    await restore();

    await expect(item.said).toHaveText('Half works');
  });

  test('answered by Pilot stays open, Pilot’s answer in its block, boxed only when it is no option', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Pilot’s'), members: [me.handle!] });
    const option = await projects.place(id, { kind: 'action', title: 'Try the lamp', text: PILOTS('Works') });
    const words = await projects.place(id, { kind: 'action', title: 'Try it again', text: PILOTS('Half works') });
    await timeline.open(id);

    for (const [action, answer, boxed] of [
      [option, 'Works', false],
      [words, 'Half works', true],
    ] as const) {
      const { root, block } = timeline.item(action);
      await expect(root).toHaveAttribute('data-state', 'open');
      await expect(block.who.locator('.avatar')).toHaveAttribute('title', 'Pilot');
      const said = block.said.locator('.said');
      await expect(said).toHaveText(answer);
      if (boxed) {
        await expect(said).toHaveClass(/\bboxed\b/);
      } else {
        await expect(said).not.toHaveClass(/\bboxed\b/);
      }
    }
  });
});

test.describe('A done action', () => {
  test('reads its answer alone, and opens on its chevron to its controls, standing and taking nothing, then closes again', async ({
    people,
    projects,
    timeline,
    overlay,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Done'), members: [me.handle!] });
    const optioned = await projects.place(id, { kind: 'action', title: 'Try the lamp', text: OPTIONS });
    const plain = await projects.place(id, { kind: 'action', title: 'Plug it in', text: ACTION });
    await projects.answer(optioned, 'A1', 'Works', 'The light is on');
    await projects.markDone(plain, 'A1', 'Plugged in');

    for (const [action, said, note] of [
      [optioned, 'Works', 'The light is on'],
      [plain, 'Done', 'Plugged in'],
    ] as const) {
      await timeline.open(id);
      await timeline.item(action).lineTitle.click();
      const block = overlay.blockAt('A1');
      await expect(overlay.doneChip).toHaveText('Done');
      await expect(block.root).toHaveAttribute('data-closed', 'true');
      await expect(block.said.locator('.said')).toHaveText(said);
      await expect(block.note).toHaveText(note);
      await expect(block.paste).toHaveCount(0);
      await expect(block.toggle).toHaveAttribute('aria-expanded', 'false');
      await expect(block.toggle).toHaveAttribute('aria-label', 'Show expansion list');

      await block.toggle.click();
      await expect(block.root).toHaveAttribute('data-closed', 'false');
      await expect(block.toggle).toHaveAttribute('aria-expanded', 'true');
      await expect(block.toggle).toHaveAttribute('aria-label', 'Show only the answer');
      await expect(block.said.locator('.said')).toHaveText(said);
      await expect(block.paste).toBeDisabled();
      if (action === optioned) {
        await expect(block.acts).toHaveText(['Works', "Doesn't"]);
        for (const act of await block.acts.all()) await expect(act).toBeDisabled();
        await expect(block.other).toBeDisabled();
        await expect(block.done).toHaveCount(0);
      } else {
        await expect(block.done).toBeDisabled();
        await expect(block.acts).toHaveCount(0);
      }

      await block.toggle.click();
      await expect(block.root).toHaveAttribute('data-closed', 'true');
      await expect(block.paste).toHaveCount(0);
      await expect(block.acts).toHaveCount(0);
      await expect(block.done).toHaveCount(0);
    }
  });
});
