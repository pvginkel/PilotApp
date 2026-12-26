/** The timeline's feed: where it opens and stands, and what it follows (F1.6, F8.2). */

import { describe, expect, test } from 'vitest';
import { boxOf } from '@/testing/boxes';
import { feedOf } from '@/testing/feed';
import { ADA } from '@/testing/on-timeline';
import { block, item, option, PILOT, prose, timeline } from '@/testing/timeline';

const NOTICE = 'The suite is green.\n\nIt ran in nine minutes, and nothing was skipped.';
/** Taller than the window. */
const LONG = Array.from({ length: 24 }, (_, index) => `Paragraph ${index + 1} of a long text.`).join('\n\n');

const opening = item({ id: 'opening', kind: 'opening', title: 'The trip', body: null, author: ADA, words: 'Plan the camping trip.' });
const notice = (id: string, text = NOTICE) => item({ id, kind: 'notice', title: `Notice ${id}`, body: [prose(text)] });
/** An opening and twelve notices, more than the window holds. */
const long = [opening, ...Array.from({ length: 12 }, (_, index) => notice(`n${index + 1}`))];

describe('The timeline', () => {
  test('a short timeline stands at its top', async () => {
    const { screen, root, item: box } = await feedOf({ data: timeline([opening]) });
    const feed = boxOf(root);
    // The column's padding and the day divider's margin above it.
    expect(Math.abs(boxOf(screen.getByTestId('timeline.divider.day')).top - feed.top - (20 + 26))).toBeLessThan(1.5);
    expect(boxOf(box('opening')).bottom).toBeLessThan(feed.top + feed.height / 2);
  });

  test('leaves no band under the last item at its end: 20 px of the column’s padding', async () => {
    const { screen, root, fromEnd, item: box } = await feedOf({ data: timeline(long) });
    await expect.poll(fromEnd).toBeLessThan(2);
    expect(getComputedStyle(screen.css('.feed-inner').element()).padding).toBe('20px 24px');
    // The column's padding and the item's own margin.
    expect(Math.abs(boxOf(root).bottom - boxOf(box('n12')).bottom - (20 + 8))).toBeLessThan(1.5);
  });

  test('at its end, follows long items arriving to their end, their Read under their whole text, three in a row', async () => {
    const { item: box, fromEnd, redraw } = await feedOf({ data: timeline(long) });
    await expect.poll(fromEnd).toBeLessThan(2);
    const arrived = ['a1', 'a2', 'a3'].map((id) => notice(id, LONG));
    for (const count of [1, 2, 3]) {
      await redraw({ data: timeline([...long, ...arrived.slice(0, count)]) });
      await expect.element(box(`a${count}`).getByTestId('timeline.item.read')).toBeInViewport();
      await expect.poll(fromEnd).toBeLessThan(2);
    }
  });

  test('a block the reader opened at its end and closed again leaves the timeline at its end, following what arrives', async () => {
    const options = ['Dome', 'Tunnel', 'Tarp', 'Bivvy', 'Hammock', 'Van'].map((label) => option(label));
    const settled = block({ options, answer: 'Dome', at: '2026-10-20T09:00:00Z', by: PILOT });
    const items = [...long, item({ id: 'tent', body: [{ type: 'block', block: settled }] })];
    const { item: box, fromEnd, redraw } = await feedOf({ data: timeline(items) });
    await expect.poll(fromEnd).toBeLessThan(2);
    const toggle = box('tent').getByTestId('timeline.block.toggle');
    const rows = box('tent').getByTestId('timeline.block.option');

    await toggle.click();
    await expect.element(rows).toHaveLength(6);
    await expect.poll(fromEnd).toBeGreaterThan(100);
    await toggle.click();
    await expect.element(rows).toHaveLength(1);
    await expect.poll(fromEnd).toBeLessThan(2);

    await redraw({ data: timeline([...items, notice('later')]) });
    await expect.poll(fromEnd).toBeLessThan(2);
  });
});
