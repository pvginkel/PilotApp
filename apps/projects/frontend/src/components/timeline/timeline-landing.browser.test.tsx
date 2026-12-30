/**
 * Where an address of the timeline lands (F97, F185.7): where reading starts, an item's top at the
 * top of the view, whatever its height, and a block's own section's heading where it has one, else
 * the block's top; the flash on the item or the block, never both. An address the timeline draws
 * nothing for leaves it at its end.
 */

import { describe, expect, test } from 'vitest';
import { commands, page } from 'vitest/browser';
import type { BodyPart, TimelineItem } from '@/hooks/use-timeline';
import { boxOf } from 'pilot-ui/testing/boxes';
import { BLOCK_MARGIN, endFlash, feedOf, ITEM_MARGIN } from '@/testing/feed';
import { newToasts } from '@/testing/mount';
import { ADA } from '@/testing/on-timeline';
import { block, done, item, option, prose, timeline } from '@/testing/timeline';

const opening = item({ id: 'opening', kind: 'opening', title: 'The trip', body: null, author: ADA, words: 'Plan the camping trip.' });
/** Enough notices after what is gone to that the feed, at its end, shows none of it. */
const notices = Array.from({ length: 12 }, (_, index) =>
  item({ id: `n${index + 1}`, kind: 'notice', title: `Notice ${index + 1}`, body: [prose('A notice that takes\n\na few lines\n\nof the timeline.')] }),
);

const TENT = block({ options: [option('Dome', { text: 'up in five minutes' }), option('Tunnel')] });
const ASK: BodyPart[] = [prose('Which tent for the trip?'), { type: 'block', block: TENT }];
/** An ask under a heading of its own, after words outside every section. */
const HEADED: BodyPart[] = [
  prose('We leave on Friday.'),
  prose('## Which tent?\n\nThe forecast says rain all weekend.\n\nWhich tent for the trip?', TENT.id),
  { type: 'block', block: { ...TENT, section: { heading: 'Which tent?' } } },
];
const decision = item({ id: 'tent', title: 'Which tent?', body: ASK });

/** The feed opened at an address of `which`, or of a block of it, the notices after it. */
async function openedAt(which: TimelineItem, blockId: string | null = null) {
  const items = which.kind === 'opening' ? [opening, ...notices] : [opening, which, ...notices];
  const { item: box, root: feed, ...rest } = await feedOf({ data: timeline(items), address: { item: which.id, block: blockId, press: undefined } });
  const root = box(which.id);
  return { ...rest, feed, root, block: root.getByTestId('timeline.block') };
}

describe('An item’s address', () => {
  test('of an item taller than the view puts its top at the top of the view, not its middle', async () => {
    await page.viewport(1280, 520);
    await commands.desktopScreen();
    const paragraphs = Array.from({ length: 30 }, (_, index) => `Paragraph ${index + 1} of the trip.`).join('\n\n');
    const at = await openedAt({ ...decision, body: [prose(paragraphs), ...ASK] });

    await expect.element(at.root).toHaveClass('flash');
    await expect.poll(() => at.topOf(at.root)).toBe(ITEM_MARGIN);
    expect(boxOf(at.root).height).toBeGreaterThan(boxOf(at.feed).height);
    await expect.element(at.block).not.toBeInViewport();
  });

  test('of the opening goes to the opening and flashes its words', async () => {
    const at = await openedAt(opening);

    await expect.element(at.root).toHaveClass('flash');
    await expect.element(at.root).toBeInViewport();
    await expect.poll(() => at.topOf(at.root)).toBe(ITEM_MARGIN);
    endFlash(at.root);
    await expect.element(at.root).not.toHaveClass('flash');
  });

  test('that the timeline draws nothing for leaves it at its end', async () => {
    const toasts = newToasts();
    const data = timeline([opening, decision, ...notices]);
    const { screen, fromEnd } = await feedOf({ data, address: { item: 'nowhere', block: null, press: undefined } }, { toasts });

    // It is gone to once the read it asks for has landed without it, which the toast then says.
    await expect.poll(() => toasts.showError.mock.calls.length).toBe(1);
    await expect.poll(fromEnd).toBeLessThan(2);
    expect(screen.css('.fresh, .flash').elements()).toEqual([]);
  });
});

describe('A block’s address', () => {
  test('goes to the block, its top at the top of the view where it has no section of its own, and flashes it, not its item', async () => {
    const at = await openedAt(decision, 'D1');

    await expect.element(at.block).toHaveClass('flash');
    await expect.element(at.block).toBeInViewport();
    await expect.poll(() => at.topOf(at.block)).toBe(BLOCK_MARGIN);
    await expect.element(at.root).not.toHaveClass('flash');
    endFlash(at.block);
    await expect.element(at.block).not.toHaveClass('flash');
    expect(at.fromEnd()).toBeGreaterThan(100);
  });

  test.each([
    { within: 'a document', which: item({ id: 'trip', kind: 'document', title: 'The trip', body: HEADED, word_count: 20 }) },
    { within: 'a one-ask item', which: item({ id: 'tent', title: 'Which one?', body: HEADED }) },
  ])('with a section of its own puts the section’s heading at the top of the view, and flashes the block: in $within', async ({ which }) => {
    const at = await openedAt(which, 'D1');

    await expect.element(at.block).toHaveClass('flash');
    await expect.poll(() => at.topOf(at.root.getByRole('heading', { name: 'Which tent?' }))).toBe(BLOCK_MARGIN);
    await expect.element(at.root).not.toHaveClass('flash');
    endFlash(at.block);
    await expect.element(at.block).not.toHaveClass('flash');
  });

  test('of a confirmation goes to its card’s block', async () => {
    const push = block({ id: 'C1', confirmation: true, proposal: 'Push the release' });
    const at = await openedAt(item({ id: 'push', kind: 'confirmation', title: 'Push it?', body: [prose('The tag is cut.'), { type: 'block', block: push }] }), 'C1');

    await expect.element(at.block).toHaveAttribute('data-block-id', 'C1');
    await expect.element(at.block).toHaveClass('flash');
    await expect.element(at.block.getByTestId('timeline.confirm.yes')).toBeInViewport();
    await expect.poll(() => at.topOf(at.block)).toBe(BLOCK_MARGIN);
    await expect.element(at.root).not.toHaveClass('flash');
    endFlash(at.block);
    await expect.element(at.block).not.toHaveClass('flash');
  });

  test('goes to its item where the timeline draws no such block: a done item’s line', async () => {
    const answered = block({ id: 'Q1', kind: 'question', answer: 'The quiet one', by: ADA, at: '2026-10-20T09:20:00Z' });
    const at = await openedAt(item({ id: 'lake', kind: 'question', title: 'Which lake?', body: [{ type: 'block', block: answered }], done: done({ by: ADA }) }), 'Q1');

    await expect.element(at.root.getByTestId('timeline.line')).toBeVisible();
    await expect.element(at.root).toHaveClass('flash');
    await expect.element(at.root).toBeInViewport();
    await expect.poll(() => at.topOf(at.root)).toBe(ITEM_MARGIN);
  });

  test('goes to its item where the timeline draws no such block: a block the item lacks', async () => {
    const at = await openedAt(decision, 'D9');

    await expect.element(at.root).toHaveClass('flash');
    await expect.element(at.root).toBeInViewport();
    await expect.poll(() => at.topOf(at.root)).toBe(ITEM_MARGIN);
    await expect.element(at.block).not.toHaveClass('flash');
  });
});
