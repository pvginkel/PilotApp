/**
 * A question answered inline (F20): the growing field (F115), "Your answer", and Send, Enter
 * breaking the line and Ctrl+Enter sending (F110), its height
 * src/components/shared/text-field.browser.test.tsx's; the answer saved as given, the item's done
 * (F32.1, F32.3); Pilot's boxed (F20.2) and closed until opened; done, its answer with no chevron,
 * which would open to nothing more (F31.2); and either person answering one meant for the other
 * (F107.1).
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

const ZONE = 'Europe/Amsterdam';
test.use({ timezoneId: ZONE });
const clock = (at: string) => new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: ZONE }).format(new Date(at));

const ASK = 'Where do we pitch?';
const QUESTION = `${ASK}\n\n\`\`\`question id=Q1\n\`\`\`\n`;
const PILOTS = '```question id=Q1\nanswer: Lake Garda\nby: agent\nat: 2026-10-20T09:00:00Z\nnote: The closest one.\n```\n';

test.describe('A question', () => {
  test('is a field, “Your answer”, and Send, held until something is typed; Enter breaks the line and Ctrl+Enter sends it as typed', { tag: '@core' }, async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Question'), members: [me.handle!] });
    const question = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION });
    await timeline.open(id);
    const item = timeline.item(question);
    const { block } = item;

    await expect(item.kind).toHaveText('Question');
    await expect(item.text).toHaveText(ASK);
    await expect(block.head).toHaveCount(0);
    await expect(block.answerField).toHaveAttribute('placeholder', 'Your answer');
    await expect(block.answerSend).toHaveText('Send');
    await expect(block.answerSend).toBeDisabled();
    await expect(block.other).toHaveCount(0);

    await block.answerField.pressSequentially('Lake Como,');
    await block.answerField.press('Enter');
    await block.answerField.pressSequentially('the north shore.');
    await expect(block.answerField).toHaveValue('Lake Como,\nthe north shore.');
    await expect(block.answerSend).toBeEnabled();
    await expect(item.root).toHaveAttribute('data-state', 'open');

    await block.answerField.press('Control+Enter');
    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.said).toHaveText('Lake Como, the north shore.');
    expect(await projects.block(id, question)).toMatchObject({
      answer: 'Lake Como,\nthe north shore.',
      note: null,
      via: 'app',
      by: { kind: 'person', handle: me.handle },
    });
  });

  test('answered by Pilot reads boxed and closed, and opens to the field holding it, for the person’s answer to replace', async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Pilot’s'), members: [me.handle!] });
    const question = await projects.place(id, { kind: 'question', title: 'Which lake?', text: PILOTS });
    await timeline.open(id);
    const item = timeline.item(question);
    const { block } = item;

    await expect(item.root).toHaveAttribute('data-state', 'open');
    await expect(block.kind).toHaveText('Question');
    await expect(block.answered).toHaveText('Answered');
    await expect(block.time).toHaveText(clock('2026-10-20T09:00:00Z'));
    await expect(block.who.locator('.avatar')).toHaveAttribute('title', 'Pilot');
    await expect(block.said.locator('.said')).toHaveText('Lake Garda');
    await expect(block.said.locator('.said')).toHaveClass(/\bboxed\b/);
    await expect(block.note).toHaveText('The closest one.');
    await expect(block.answerField).toHaveCount(0);
    // Its chevron says what a press shows, closed and open, by its name and its tooltip.
    await expect(block.toggle).toHaveAttribute('aria-expanded', 'false');
    await expect(block.toggle).toHaveAccessibleName('Show expansion list');
    await expect(block.toggle).toHaveAttribute('title', 'Show expansion list');

    await block.toggle.click();
    await expect(block.toggle).toHaveAttribute('aria-expanded', 'true');
    await expect(block.toggle).toHaveAccessibleName('Show only the answer');
    await expect(block.toggle).toHaveAttribute('title', 'Show only the answer');
    await expect(block.said).toHaveCount(0);
    await expect(block.answerField).toHaveValue('Lake Garda');
    await block.answerField.fill('Lake Como');
    await block.answerField.press('Meta+Enter');
    await expect(item.said).toHaveText('Lake Como');
    expect(await projects.block(id, question)).toMatchObject({ answer: 'Lake Como', note: null, by: { handle: me.handle } });
  });

  test('done, reads its answer boxed with no chevron, since it opens to nothing more', async ({ people, projects, timeline, overlay }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Done'), members: [me.handle!] });
    const own = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION });
    const pilots = await projects.place(id, { kind: 'question', title: 'Which month?', text: PILOTS });
    await projects.answer(own, 'Q1', 'Lake Como');
    await projects.transition(id, 'finished');

    for (const [question, answer] of [
      [own, 'Lake Como'],
      [pilots, 'Lake Garda'],
    ] as const) {
      await timeline.open(id);
      await timeline.item(question).lineTitle.click();
      const block = overlay.blockAt('Q1');
      await expect(overlay.doneChip).toHaveText('Done');
      await expect(block.root).toHaveAttribute('data-closed', 'true');
      await expect(block.answered).toBeVisible();
      await expect(block.said.locator('.said')).toHaveText(answer);
      await expect(block.said.locator('.said')).toHaveClass(/\bboxed\b/);
      await expect(block.toggle).toHaveCount(0);
      await expect(block.answerField).toHaveCount(0);
    }
  });

  test('meant for the other person is answered by either', async ({ people, projects, timeline }) => {
    const ben = makeUnique('ben', 8);
    await people.other(ben, 'Ben Example');
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Hers'), members: [me.handle!, ben] });
    const question = await projects.place(id, { kind: 'question', title: 'Which bike?', text: `---\nfor: ${ben}\n---\n\n${QUESTION}` });
    await timeline.open(id);
    const item = timeline.item(question);

    await expect(item.forUser).toHaveText('for Ben Example');
    await item.block.answerField.fill('The red one');
    await item.block.answerSend.click();
    await expect(item.said).toHaveText('The red one');
    expect((await projects.block(id, question)).by).toMatchObject({ handle: me.handle });
  });
});
