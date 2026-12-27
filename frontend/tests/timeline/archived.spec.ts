/**
 * An archived project takes Bring back alone (D012), as an open page has it: a decision's options
 * stand disabled, a done item's Undo is gone and the chat's composer takes no message from the
 * archive on, until Bring back. Every other close is src/components/timeline/archived.browser.test.tsx's,
 * and the composer as it then stands src/components/chat/project-composer.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

const DECISION = '```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n';
const QUESTION = '```question id=Q1\n```\n';

test.describe('An archived project’s timeline', () => {
  test('stands a close disabled and drops Undo, as the API refuses them, until Bring back', { tag: '@live' }, async ({ people, projects, timeline, chat, deploymentSse }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Shelved'), members: [me.handle!] });
    const tent = timeline.item(await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION })).block.option('Dome');
    const answeredId = await projects.place(id, { kind: 'question', title: 'Which month?', text: QUESTION });
    await projects.answer(answeredId, 'Q1', 'May');
    const answered = timeline.item(answeredId);
    await timeline.open(id);
    await deploymentSse.ensureConnected();
    await expect(tent).toBeEnabled();
    await answered.line.hover();
    await expect(answered.undo).toBeVisible();

    await projects.transition(id, 'archived');
    await expect(tent).toBeDisabled();
    await expect(answered.undo).toHaveCount(0);
    await expect(chat.archived).toBeVisible();

    await projects.transition(id, 'brought_back');
    await expect(tent).toBeEnabled();
    await expect(chat.archived).toHaveCount(0);
    await answered.line.hover();
    await expect(answered.undo).toBeVisible();
  });
});
