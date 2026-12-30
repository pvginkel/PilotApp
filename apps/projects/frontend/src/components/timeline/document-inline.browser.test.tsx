/**
 * A short document inline on its timeline (F24.1): its prose and its blocks in their order, each
 * block in a panel of its own whose head names its kind (F31.1), over its segment bar and *Send
 * answers* (F33); a segment going to its block; a confirmation among its blocks, answered Yes
 * (F22.7); and Pilot's dots at an item's end while Pilot writes it (F35), then *Edited <time>* in
 * its head (F28.7). What it sends is document-send.browser.test.tsx's, a section Pilot settled
 * document-settled.browser.test.tsx's.
 */

import { describe, expect, test, vi } from 'vitest';
import { commands, page } from 'vitest/browser';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { classesIn, documentIn, inline, PITCH, trip } from '@/testing/document';
import { BLOCK_MARGIN, feedOf } from '@/testing/feed';
import { boxOfItem } from '@/testing/item-box';
import { ADA } from '@/testing/on-timeline';
import { confirmation, item, prose, timeline } from '@/testing/timeline';
import { kept, writes } from '@/testing/writes';

describe('A short document', () => {
  test('stands inline: its title, its prose and every block in a panel of its own in their order, the segment bar beside Send answers', async () => {
    const { root, kind, title } = await boxOfItem(inline());
    const { text, blockAt, segments, bar, send, unsent, edited, writing } = documentIn(root);

    await expect.element(kind).toHaveTextContent('Document · 3');
    await expect.element(title).toHaveTextContent('The trip');
    expect(classesIn(text)).toEqual(['prose', 'prose', 'block open', 'prose', 'block open', 'prose', 'block open', 'prose']);
    const proses = text.css(':scope > .prose');
    await expect.element(proses.first()).toHaveTextContent('We leave on Friday.');
    await expect.element(proses.nth(1).css('h2')).toHaveTextContent('Which tent?');
    await expect.element(proses.last()).toHaveTextContent('We pack on Thursday.');

    // Each block's head names its kind, as the item's head does not; none is answered.
    await expect.element(blockAt('D1').kind).toHaveTextContent('Decision');
    await expect.element(blockAt('D1').options).toHaveLength(2);
    await expect.element(blockAt('Q1').kind).toHaveTextContent('Question');
    await expect.element(blockAt('Q1').field).toHaveAttribute('placeholder', 'Default: Lake Garda');
    await expect.element(blockAt('A1').kind).toHaveTextContent('Action');
    await expect.element(blockAt('A1').done).toHaveTextContent('Done');
    expect(root.getByTestId('timeline.block.answered').query()).toBeNull();

    expect(segments.elements().map((segment) => segment.getAttribute('title'))).toEqual([
      'Which tent? · open',
      'Where do we pitch? · open',
      'Book the van · open',
    ]);
    // The action has no recommendation: nothing sends until it is done.
    await expect.element(send).toHaveTextContent('Send answers');
    await expect.element(send).toBeDisabled();
    const [barAt, sendAt] = [boxOf(bar), boxOf(send)];
    expect(sendAt.left).toBeGreaterThan(barAt.right);
    expect(Math.abs(sendAt.top + sendAt.height / 2 - (barAt.top + barAt.height / 2))).toBeLessThan(2);

    for (const absent of [unsent, edited, writing]) expect(absent.query()).toBeNull();
  });

  test('a segment goes to its block, its section’s heading at the top of the view, and flashes the block', async () => {
    await page.viewport(1280, 420);
    await commands.desktopScreen();
    const opening = item({ id: 'opening', kind: 'opening', title: 'The trip', body: null, author: ADA, words: 'Plan the camping trip.' });
    const { item: box, topOf } = await feedOf({ data: timeline([opening, inline({ id: 'trip' })]) });
    const { blockAt, segment } = documentIn(box('trip'));
    const tent = blockAt('D1').root;
    await expect.element(tent).not.toBeInViewport();

    await segment('D1').click();
    await expect.element(tent).toHaveClass('flash');
    await expect.element(tent).toBeInViewport();
    await expect.poll(() => topOf(box('trip').getByRole('heading', { name: 'Which tent?' }))).toBe(BLOCK_MARGIN);
  });
});

test('A confirmation block in a document is answered Yes through its button, its proposal over Yes and No, the document staying open and Unsent', async () => {
  const push = confirmation();
  const release = (confirm = push) =>
    inline({
      title: 'The release',
      body: [prose('The tag is cut and the notes are written.'), { type: 'block', block: confirm }, { type: 'block', block: { ...PITCH, default: null } }],
    });
  const answer = vi.fn<TimelineWrites['answer']>(() => Promise.resolve(kept()));
  const { root, redraw } = await boxOfItem(release(), { writes: writes({ answer }) });
  const { blockAt, unsent } = documentIn(root);
  const { root: panel, kind, yes, no, send, said, answered } = blockAt('C1');
  const proposal = panel.getByTestId('timeline.confirm.proposal');

  await expect.element(kind).toHaveTextContent('Confirm');
  await expect.element(proposal).toHaveTextContent('Push the release to production');
  expect((yes.element() as HTMLElement).className).toBe('btn btn-primary');
  expect((no.element() as HTMLElement).className).toBe('btn');
  // In a document a press answers: the block has no Send.
  expect(send.query()).toBeNull();
  expect(boxOf(yes).top).toBeGreaterThanOrEqual(boxOf(proposal).bottom);

  await yes.click();
  expect(answer.mock.calls).toEqual([[release().id, 'C1', { answer: 'Yes', note: undefined }]]);
  await redraw(release({ ...push, answer: 'Yes', by: ADA, at: '2026-10-20T09:20:00Z' }));
  await expect.element(said.css('.said')).toHaveTextContent('Yes');
  await expect.element(answered).toBeVisible();
  await expect.element(proposal).toBeVisible();
  await expect.element(unsent).toBeVisible();
  await expect.element(root).toHaveAttribute('data-state', 'open');
  await expect.element(no).toBeEnabled();
});

describe('While Pilot writes an item', () => {
  test('a document’s dots stand at the end of its text, and once the turn ended, Edited <time> in its head', async () => {
    const body = trip({ end: 'We pack on Thursday.\n\nWe pack light.' });
    const { root, redraw } = await boxOfItem(inline({ body, writing: true }));
    const { text, writing, edited } = documentIn(root);

    await expect.element(writing).toBeVisible();
    await expect.element(writing.css('.avatar')).toHaveAttribute('title', 'Pilot');
    await expect.element(writing.css('.dots > span')).toHaveLength(3);
    expect(classesIn(root.css('.item-body'))).toEqual(['item-head', 'item-title', 'inline-doc', 'typing', 'item-actions doc-actions']);
    expect(edited.query()).toBeNull();

    await redraw(inline({ body, edited_at: '2026-10-20T09:20:00Z' }));
    expect(writing.query()).toBeNull();
    await expect.element(edited).toHaveTextContent('Edited 11:20');
    await expect.element(edited.css('.avatar')).toHaveAttribute('title', 'Pilot');
    expect(textsOf(text.css(':scope > .prose')).at(-1)).toContain('We pack light.');
  });

  test.each([
    { what: 'a one-ask item', which: item({ kind: 'question', title: 'Where?', body: [prose('Where do we pitch?'), { type: 'block', block: PITCH }], writing: true }) },
    { what: 'a confirmation', which: item({ kind: 'confirmation', title: 'Ship it?', body: [prose('The tag is cut.'), { type: 'block', block: confirmation() }], writing: true }) },
  ])('its dots stand at the end of $what', async ({ which }) => {
    const { root } = await boxOfItem(which);
    await expect.element(documentIn(root).writing).toBeVisible();
    expect(classesIn(root.css('.item-body')).at(-1)).toBe('typing');
  });
});
