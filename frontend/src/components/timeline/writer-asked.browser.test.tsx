/**
 * That Pilot asked a registered document's writer about a block (F52.2): the mark in the block's head
 * inline, in the item's where the item's head is the block's, a one-ask item's and a confirmation's,
 * and nowhere on a card nor on a settled section's line (F31.5), whose block's head has it once
 * opened. No line under a title says it. The mark leads to the document at the box of the questions;
 * what the box shows and the mark in the overlay are clarification-box.browser.test.tsx's, and that
 * the mark comes live and its press opens the document there tests/work/clarification.spec.ts's.
 */

import { describe, expect, test } from 'vitest';
import type { TimelineItem } from '@/hooks/use-timeline';
import { documentIn, inline, section } from '@/testing/document';
import { feedOf } from '@/testing/feed';
import { boxOfItem } from '@/testing/item-box';
import { AT_PROJECT } from '@/testing/on-timeline';
import { block, confirmation, item, option, PILOT, timeline } from '@/testing/timeline';

const ASKED = 'Pilot asked the writer';
/** The line under a title that would say it, which stands nowhere. */
const UNDER_THE_TITLE = 'Pilot asked the writer about';

/** The kit's decisions, Pilot having asked about the second and the fourth. */
const KIT = [
  block({ options: [option('Dome'), option('Tunnel')] }),
  block({ id: 'D2', options: [option('Gas'), option('Wood')], writer_asked: true }),
  block({ id: 'D3', options: [option('Two'), option('Four')] }),
  block({ id: 'D4', options: [option('Rope'), option('Chain')], writer_asked: true }),
];
const kit = (over: Partial<TimelineItem> = {}) => inline({ title: 'The kit', body: KIT.map((each) => ({ type: 'block', block: each })), ...over });

/** The item on its timeline: the mark in its own head, and every mark of the item. */
async function onTimeline(which: TimelineItem) {
  const { root, head } = await boxOfItem(which);
  return { root, inHead: head.getByTestId('timeline.item.writer-asked'), marks: root.getByText(ASKED), ...documentIn(root) };
}

describe('The mark that Pilot asked the writer', () => {
  test('stands in the head of each block asked about, inline, and leads to the document at the questions; none in the item’s head, nor under its title', async () => {
    const { root, inHead, marks, blockAt } = await onTimeline(kit());
    const markOf = (id: string) => blockAt(id).head.getByTestId('timeline.block.writer-asked');

    for (const id of ['D2', 'D4']) {
      await expect.element(markOf(id)).toHaveTextContent(ASKED);
      await expect.element(markOf(id)).toHaveAttribute('href', `${AT_PROJECT}/documents/${kit().id}/clarification`);
    }
    for (const id of ['D1', 'D3']) {
      await expect.element(blockAt(id).head).toBeVisible();
      expect(markOf(id).query()).toBeNull();
    }
    expect(inHead.query()).toBeNull();
    await expect.element(marks).toHaveLength(2);
    await expect.element(root).not.toMatchTextContent(UNDER_THE_TITLE);
  });

  test.each([
    { what: 'a one-ask item', which: item({ kind: 'question', title: 'Where do we pitch?', body: [{ type: 'block', block: block({ id: 'Q1', kind: 'question', writer_asked: true }) }] }) },
    { what: 'a confirmation', which: item({ kind: 'confirmation', title: 'Push the camp list?', body: [{ type: 'block', block: confirmation({ writer_asked: true }) }] }) },
  ])('stands in the item’s head of $what, whose block carries none', async ({ which }) => {
    const { root, inHead, marks } = await onTimeline(which);

    await expect.element(root).toHaveAttribute('data-kind', which.kind);
    await expect.element(inHead).toHaveTextContent(ASKED);
    await expect.element(inHead).toHaveAttribute('href', `${AT_PROJECT}/documents/${which.id}/clarification`);
    await expect.element(marks).toHaveLength(1);
    await expect.element(root).not.toMatchTextContent(UNDER_THE_TITLE);
  });

  test('stands nowhere on a card', async () => {
    const { root, marks } = await onTimeline(kit({ word_count: 220 }));
    await expect.element(root.getByTestId('timeline.item.card')).toBeVisible();
    expect(marks.query()).toBeNull();
  });

  test('stands not on the line of a section Pilot settled on the reply, whose note quotes the writer, and in its block’s head once opened', async () => {
    const QUOTED = 'The writer says “The camping stove, not the van’s.”';
    const gas = block({ options: [option('Gas'), option('Wood')], answer: 'Gas', by: PILOT, at: '2026-10-20T09:00:00Z', note: QUOTED, writer_asked: true });
    const stoves = inline({ id: 'stoves', body: [...section('Which stove?', gas), ...section('How many?', block({ id: 'D2', options: [option('One'), option('Two')] }))] });
    const { item: box } = await feedOf({ data: timeline([stoves]) });
    const { line, blockAt } = documentIn(box('stoves'));

    await expect.element(line('D1').heading).toHaveTextContent('Which stove?');
    await expect.element(line('D1').answer).toHaveTextContent('Gas');
    await expect.element(line('D1').note).toHaveTextContent(QUOTED);
    expect(box('stoves').getByText(ASKED).query()).toBeNull();

    await line('D1').root.click();
    await expect.element(blockAt('D1').head.getByTestId('timeline.block.writer-asked')).toHaveTextContent(ASKED);
  });
});
