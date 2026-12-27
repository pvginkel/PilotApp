/**
 * A document inline (F24.1) in its project: each block answered in place, its answer changing until
 * the document is sent (F32.2), its segment filled and the document *Unsent* (D026), as the record
 * holds it; and *Send answers* (F24.3), at once where every block is answered, and else through its
 * dialog's Confirm, the record answering each recommended block with its recommendation (F32.5).
 * What an inline document draws is src/components/timeline/document-inline.browser.test.tsx's, and
 * the dialog document-send.browser.test.tsx's beside it.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { Projects } from '../support/projects';
import type { components } from '@/lib/api/generated/types';

type Block = components['schemas']['TimelineSchema.1fdd8ae.BlockSchema'];
type TimelineItem = components['schemas']['TimelineSchema.1fdd8ae.TimelineItemSchema'];

const TENT = '```decision id=D1\noptions:\n  - Dome: up in five minutes\n  - Tunnel\nrecommend: Dome\n```\n';
const PITCH = '```question id=Q1\ndefault: Lake Garda\n```\n';
const VAN = '```action id=A1\n```\n';
const TRIP = [
  'We leave on Friday.\n',
  '## Which tent?\n',
  TENT,
  '## Where do we pitch?\n',
  PITCH,
  '## Book the van\n',
  VAN,
  'We pack on Thursday.\n',
].join('\n');

/** An item as the API reads it. */
async function itemOf(projects: Projects, project: string, item: string): Promise<TimelineItem> {
  return (await projects.timeline(project)).items.find((each) => each.id === item)!;
}

/** A document's block as the API reads it. */
async function blockOf(projects: Projects, project: string, item: string, block: string): Promise<Block> {
  const found = await itemOf(projects, project, item);
  return found.body!.flatMap((part) => (part.type === 'block' ? [part.block] : [])).find((each) => each.id === block)!;
}

test.describe('A short document', () => {
  test('takes each answer in place and keeps it open to change until sent; its segment fills, and the document reads Unsent', { tag: ['@core', '@wire'] }, async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Answers'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: TRIP });
    await timeline.open(id);
    const item = timeline.item(trip);
    const tent = item.blockAt('D1');

    await tent.option('Tunnel').click();
    await expect(item.unsent).toHaveText('Unsent');
    await expect(item.segment('D1')).toHaveClass(/\bdone\b/);
    await expect(item.segment('D1')).toHaveAttribute('title', 'Which tent? · answered');
    await expect(item.segment('Q1')).not.toHaveClass(/\bdone\b/);
    await expect(tent.answered).toBeVisible();
    await expect(tent.option('Tunnel')).toHaveAttribute('data-chosen', 'true');
    // A person's answer stays open until Done: every option takes another answer.
    await expect(tent.option('Dome')).toBeEnabled();
    expect(await blockOf(projects, id, trip, 'D1')).toMatchObject({ answer: 'Tunnel', by: { kind: 'person', handle: me.handle } });

    await tent.option('Dome').click();
    await expect(tent.option('Dome')).toHaveAttribute('data-chosen', 'true');
    await expect(tent.option('Tunnel')).toBeEnabled();
    await expect.poll(async () => (await blockOf(projects, id, trip, 'D1')).answer).toBe('Dome');

    const pitch = item.blockAt('Q1');
    await pitch.answerField.fill('The north shore');
    await pitch.answerSend.click();
    await expect(item.segment('Q1')).toHaveClass(/\bdone\b/);
    await expect(pitch.answerField).toHaveValue('The north shore');
    await expect(pitch.answerField).toBeEditable();

    await expect(item.send).toBeDisabled();
    await item.blockAt('A1').done.click();
    await expect(item.segment('A1')).toHaveClass(/\bdone\b/);
    await expect(item.blockAt('A1').said).toHaveText('Done');
    await expect(item.send).toBeEnabled();
    await expect(item.root).toHaveAttribute('data-state', 'open');
  });

  test('sends at once when every block is answered, and is its done line', { tag: '@wire' }, async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Sent'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: TRIP });
    await projects.answer(trip, 'D1', 'Tunnel');
    await projects.answer(trip, 'Q1', 'The north shore');
    await projects.markDone(trip, 'A1');
    await timeline.open(id);
    const item = timeline.item(trip);

    await item.send.click();
    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(timeline.sendDialog.root).toHaveCount(0);
    await expect(item.lineTitle).toHaveText('The trip');
    await expect(item.said).toHaveCount(0);
    const done = await itemOf(projects, id, trip);
    expect(done.done).toMatchObject({ cause: 'marked', by: { kind: 'person', handle: me.handle } });
    expect(await blockOf(projects, id, trip, 'D1')).toMatchObject({ answer: 'Tunnel', via: 'app' });
  });

  test('sent with recommended blocks unanswered, takes each recommendation as the person’s answer on its dialog’s Confirm, and is done', { tag: '@wire' }, async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Recommended'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: TRIP });
    await projects.markDone(trip, 'A1');
    await timeline.open(id);
    const item = timeline.item(trip);
    const { sendDialog } = timeline;

    await item.send.click();
    await sendDialog.confirm.click();
    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(sendDialog.root).toHaveCount(0);
    const answer = { by: { kind: 'person', handle: me.handle }, via: 'recommended' };
    expect(await blockOf(projects, id, trip, 'D1')).toMatchObject({ answer: 'Dome', ...answer });
    expect(await blockOf(projects, id, trip, 'Q1')).toMatchObject({ answer: 'Lake Garda', ...answer });
  });
});
