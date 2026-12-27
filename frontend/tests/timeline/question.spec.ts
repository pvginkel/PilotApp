/**
 * A question answered inline (F20): what was typed over lines is sent by Ctrl+Enter (F110), saved as
 * given, the item's done (F32.1, F32.3); and the one-ask item of Pilot's own whose Send, as the
 * server reads its close, starts Pilot's work (F59.3). Its field and Send, an answer of Pilot's, a
 * done one's and one meant for the other person are
 * src/components/timeline/block-question.browser.test.tsx's, the mark of a button that starts
 * Pilot's work src/components/timeline/starts-work.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

const QUESTION = 'Where do we pitch?\n\n```question id=Q1\n```\n';

test.describe('A question', () => {
  test('of Pilot’s own, whose Send has the job’s mark under the mouse, is sent by Ctrl+Enter as typed, over its lines', { tag: ['@core', '@wire'] }, async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Question'), members: [me.handle!] });
    const question = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION, by_pilot: true });
    await timeline.open(id);
    const item = timeline.item(question);
    const { block } = item;

    await block.answerField.pressSequentially('Lake Como,');
    await block.answerField.press('Enter');
    await block.answerField.pressSequentially('the north shore.');
    await block.answerSend.hover();
    await expect(block.answerSend.locator('.job-glyph')).toBeVisible();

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
});
