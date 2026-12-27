/**
 * Undo (F14.1) in the line of an answer or a mark, a notice's Read (F23) among them, while the record
 * offers it: the item open again, its answer gone, to be answered anew (F32.3, decision 6). On an
 * item of Pilot's own, Undo stands until the brief of the job its close placed goes out, and withdraws
 * that job, which shows on its line until then and leaves no mark after (F59.1, DB decision 45). That
 * the other person's answer is taken back too, and that a finished project offers none, is the backend
 * suite's; what a notice shows is src/components/timeline/item-notice.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

const QUESTION = '```question id=Q1\n```\n';
const ACTION = '```action id=A1\n```\n';

test.describe('Undo', () => {
  test('stands in the line of an answer and opens the item again, its answer gone, to be answered anew', { tag: ['@core', '@wire'] }, async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Undo'), members: [me.handle!] });
    const question = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION });
    await timeline.open(id);
    const item = timeline.item(question);

    await item.block.answerField.fill('Lake Como');
    await item.block.answerSend.click();
    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.undo).toHaveAttribute('title', 'Undo, until a session has taken it');
    await expect(item.undo).toHaveAttribute('aria-label', 'Undo');
    await expect(item.undo.locator('svg')).toHaveClass(/\blucide-undo2\b/);

    await item.line.hover();
    await item.undo.click();
    await expect(item.root).toHaveAttribute('data-state', 'open');
    await expect(item.block.answerField).toHaveValue('');
    expect(await projects.block(id, question)).toMatchObject({ answer: null, by: null, note: null });

    await item.block.answerField.fill('Lake Garda');
    await item.block.answerSend.click();
    await expect(item.said).toHaveText('Lake Garda');
  });

  test('takes back a mark too: an action’s Done and a notice’s Read', { tag: '@wire' }, async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Marks'), members: [me.handle!] });
    const action = await projects.place(id, { kind: 'action', title: 'Plug it in', text: ACTION });
    const notice = await projects.place(id, { kind: 'notice', title: 'Storm tonight', text: 'Tie the tent down.\n' });
    await projects.markDone(action, 'A1', 'It hums');
    await timeline.open(id);
    await timeline.item(notice).read.click();
    await expect(timeline.item(notice).root).toHaveAttribute('data-state', 'done');

    for (const marked of [action, notice]) {
      await timeline.item(marked).line.hover();
      await timeline.item(marked).undo.click();
      await expect(timeline.item(marked).root).toHaveAttribute('data-state', 'open');
    }
    await expect(timeline.item(action).block.done).toBeVisible();
    await expect(timeline.item(notice).read).toBeVisible();
    expect(await projects.block(id, action)).toMatchObject({ done: null, note: null, by: null });
  });

  test('on an item of Pilot’s own withdraws the job its close placed while the pause holds it, the job on its line until then and no mark of it after, never a line of its own', { tag: '@wire' }, async ({
    people,
    projects,
    timeline,
    sessionLog,
    page,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Withdrawn'), members: [me.handle!], paused: true });
    const question = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION, by_pilot: true });
    await timeline.open(id);
    const item = timeline.item(question);

    await item.block.answerField.fill('Lake Como');
    await item.block.answerSend.click();
    await expect(item.root).toHaveAttribute('data-state', 'done');
    const job = (await projects.timeline(id)).items.find((each) => each.kind === 'work')!;
    expect(job).toMatchObject({ title: 'Deciding what is next', done: null, work: { state: 'held', held_reason: 'paused' } });
    await expect(timeline.item(job.id).root).toHaveCount(0);
    await expect(item.job.root).toHaveAttribute('data-form', 'running');
    await expect(item.job.root).toHaveAttribute('data-state', 'held');
    await expect(item.job.root).toHaveText('Deciding what is next');
    await expect(item.job.pulse).toBeVisible();
    await item.job.root.click();
    await expect(sessionLog.cue).toHaveText('Paused');
    await page.keyboard.press('Escape');
    await expect(sessionLog.overlay).toHaveCount(0);
    await item.line.hover();
    await expect(item.undo).toBeVisible();

    await item.undo.click();

    await expect(item.root).toHaveAttribute('data-state', 'open');
    await expect(item.job.root).toHaveCount(0);
    await expect(timeline.item(job.id).root).toHaveCount(0);
    const withdrawn = (await projects.timeline(id)).items.find((each) => each.id === job.id)!;
    expect(withdrawn.done).toMatchObject({ cause: 'withdrawn', by: null, undo: false });
    expect(withdrawn.work).toMatchObject({ state: 'stopped', stopped_by: null });
    expect((await projects.item(id, question)).job).toBeNull();
  });
});
