/** The timeline's feed: where it opens and stands, and what it follows (F1.6, F8.2). */

import { describe, expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { boxOf } from 'pilot-ui/testing/boxes';
import { endFlash, feedOf } from '@/testing/feed';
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

  test('opens at its end, follows new items there with a flash, and stays where the reader scrolled', async () => {
    const { screen, item: box, fromEnd, scrollTop, scrollTo, redraw } = await feedOf({ data: timeline(long) });
    // The first read flashes nothing.
    expect(screen.css('.fresh').query()).toBeNull();
    await expect.poll(fromEnd).toBeLessThan(2);
    expect(scrollTop()).toBeGreaterThan(0);

    const arrived = [...long, notice('arrived')];
    await redraw({ data: timeline(arrived) });
    await expect.element(box('arrived')).toHaveClass('fresh');
    await expect.element(box('arrived')).toBeInViewport();
    await expect.poll(fromEnd).toBeLessThan(2);
    await expect.element(box('n1')).not.toHaveClass('fresh');
    endFlash(box('arrived'));
    await expect.element(box('arrived')).not.toHaveClass('fresh');

    await scrollTo(0);
    await redraw({ data: timeline([...arrived, notice('later')]) });
    await expect.element(box('later')).toHaveClass('fresh');
    expect(scrollTop()).toBe(0);
    await expect.element(box('later')).not.toBeInViewport();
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

  test('the reader’s own Details at its end unfolds downward, and the timeline no longer follows its end', async () => {
    const push = block({ id: 'C1', confirmation: true, proposal: 'Push the release' });
    const items = [...long, item({ id: 'ship', kind: 'confirmation', title: 'Ship it?', body: [prose(LONG), { type: 'block', block: push }] })];
    const { item: box, fromEnd, scrollTop, topOf, redraw } = await feedOf({ data: timeline(items) });
    const details = box('ship').getByTestId('timeline.confirm.details');
    await expect.element(details).toBeInViewport();
    await expect.poll(fromEnd).toBeLessThan(2);
    const [top, head] = [scrollTop(), topOf(box('ship').getByTestId('timeline.item.head'))];

    await details.click();
    await expect.element(box('ship').getByTestId('timeline.confirm.prose').css('p')).toHaveLength(24);
    await expect.poll(fromEnd).toBeGreaterThan(100);
    expect(scrollTop()).toBe(top);
    expect(Math.abs(topOf(box('ship').getByTestId('timeline.item.head')) - head)).toBeLessThan(1);

    await redraw({ data: timeline([...items, notice('later')]) });
    await expect.element(box('later')).toBeInTheDocument();
    expect(scrollTop()).toBe(top);
    await expect.element(box('later')).not.toBeInViewport();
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

describe('The timeline on a phone', () => {
  /** A phone's zoom until a size is picked, 107 % (pilot-ui's size.ts). */
  const PHONE_ZOOM = 32 / 30;

  test('leaves no band under the last item at its end: 12 px of the column’s padding', async () => {
    await page.viewport(390, 844);
    const { screen, root, fromEnd, item: box } = await feedOf({ data: timeline(long) });
    await expect.poll(fromEnd).toBeLessThan(2);
    expect(getComputedStyle(screen.css('.feed-inner').element()).padding).toBe('12px');
    // The column's padding and the item's own margin.
    expect(Math.abs(boxOf(root).bottom - boxOf(box('n12')).bottom - (12 + 8) * PHONE_ZOOM)).toBeLessThan(1);
  });

  test('cuts a step’s long name short of the divider’s end, a line before it and a line after it, its face the page’s, and scrolls only down', async () => {
    await page.viewport(390, 844);
    const title = 'Build the card that shows every running session of the fleet, its environment and its turn';
    const { screen, root } = await feedOf({ data: timeline([opening, { ...notice('built'), step: { id: 'build', title } }]) });
    const divider = screen.getByTestId('timeline.divider.step');
    const name = divider.css('.name');
    await expect.element(name).toHaveTextContent(title);
    expect(name.element().scrollWidth).toBeGreaterThan(name.element().clientWidth);
    expect(getComputedStyle(name.element()).textOverflow).toBe('ellipsis');

    const line = (pseudo: string) => {
      const { width, height, backgroundColor } = getComputedStyle(divider.element(), pseudo);
      return { width: parseFloat(width), height: parseFloat(height), drawn: backgroundColor !== 'rgba(0, 0, 0, 0)' };
    };
    const before = line('::before');
    expect(before.width).toBeCloseTo(24, 1);
    expect(before.height).toBeCloseTo(1, 1);
    expect(before.drawn).toBe(true);
    expect(line('::after')).toEqual(before);
    // Each line and its gap beside the name.
    const [row, cut] = [boxOf(divider), boxOf(name)];
    expect(cut.left - row.left).toBeCloseTo(36 * PHONE_ZOOM, 0);
    expect(row.right - cut.right).toBeCloseTo(36 * PHONE_ZOOM, 0);
    const { fontFamily } = getComputedStyle(divider.element());
    expect(fontFamily).toBe(getComputedStyle(document.body).fontFamily);
    expect(fontFamily).not.toMatch(/monospace/);
    expect(root.element().scrollWidth - root.element().clientWidth).toBeLessThanOrEqual(0);
  });
});
