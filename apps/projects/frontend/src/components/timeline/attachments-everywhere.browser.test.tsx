/**
 * The attachments' chips on every item the timeline draws that carries one (F17.5, F36), whatever
 * its form: a one-ask item, a notice, a confirmation's card, an inline document, a document's card
 * and a review's, and the opening. How a chip is drawn, and a done line's indicator, are
 * attachments.browser.test.tsx's.
 */

import { expect, test } from 'vitest';
import { textsOf } from 'pilot-ui/testing/boxes';
import { classesIn, inline, trip } from '@/testing/document';
import { feedOf } from '@/testing/feed';
import { ADA } from '@/testing/on-timeline';
import { attachment, block, confirmation, item, option, prose, timeline } from '@/testing/timeline';

test('a chip each stands on every item the timeline draws that carries one, the opening included, and none on an item without', async () => {
  const tent = block({ options: [option('Dome'), option('Tunnel')] });
  const [opening, decision, ...others] = [
    item({ id: 'opening', kind: 'opening', title: null, body: null, author: ADA, words: 'Let us camp by the lake.' }),
    item({ id: 'decision', title: 'Which tent?', body: [prose('Which tent for the trip?'), { type: 'block', block: tent }] }),
    item({ id: 'notice', kind: 'notice', title: 'The van is booked', body: [prose('Pick it up on Friday.')] }),
    item({ id: 'confirmation', kind: 'confirmation', title: 'Ship 1.2?', body: [prose('The tag is cut.'), { type: 'block', block: confirmation() }] }),
    inline({ id: 'inline', title: 'The short trip' }),
    inline({ id: 'card', title: 'The trip', summary: 'Where we go, what we take and who drives.', body: trip(), word_count: 182 }),
    item({ id: 'review', kind: 'review', title: 'The plan', body: [prose('Read the plan through.')], word_count: 4, read_minutes: 1 }),
  ].map((each, index) => ({ ...each, attachments: [attachment(`Sketch ${index + 1}`)] }));
  decision.attachments.push(attachment('Second sketch'));
  const bare = item({ id: 'bare', kind: 'notice', title: 'Nothing attached', body: [prose('Just words.')] });
  const { root, item: at } = await feedOf({ data: timeline([opening, decision, ...others, bare]) });
  const chipsOf = (id: string) => at(id).getByTestId('timeline.attachment');

  await expect.element(root.getByTestId('timeline.opening').getByTestId('timeline.attachment')).toHaveAttribute('data-attachment-id', opening.attachments[0].id);
  for (const { id, attachments } of [opening, decision, ...others]) {
    await expect.element(chipsOf(id)).toHaveLength(attachments.length);
    expect(textsOf(chipsOf(id))).toEqual(attachments.map(({ title }) => title));
    expect(chipsOf(id).elements().map((chip) => chip.getAttribute('data-attachment-id'))).toEqual(attachments.map((each) => each.id));
  }
  // On a card, between its progress and its actions, as the mockup's.
  for (const id of ['card', 'review']) {
    const order = classesIn(at(id).getByTestId('timeline.item.card'));
    expect(order.indexOf('attachments')).toBe(order.indexOf('progress') + 1);
    expect(order.indexOf('item-actions')).toBe(order.indexOf('attachments') + 1);
  }
  await expect.element(at('bare')).toBeVisible();
  expect(chipsOf('bare').query()).toBeNull();
});
