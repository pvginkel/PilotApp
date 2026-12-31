/** Where the address of a folded item, or of a block of one, lands (F12.3, F97): at its box, folded still. An unfolded one's is timeline-landing.browser.test.tsx's. */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import type { TimelineItem } from '@/hooks/use-timeline';
import { inline, PITCH, section, TENT } from '@/testing/document';
import { feedOf, ITEM_MARGIN } from '@/testing/feed';
import { ADA } from '@/testing/on-timeline';
import { item, prose, timeline } from '@/testing/timeline';

/** A phone's zoom until a size is picked, 107 % (pilot-ui's size.ts). */
const PHONE_ZOOM = 32 / 30;

const LONG = Array.from({ length: 12 }, (_, index) => `Paragraph ${index + 1}: tie the tent down before the wind turns.`).join('\n\n');
const opening = item({ id: 'opening', kind: 'opening', title: 'The trip', body: null, author: ADA, words: 'Plan the camping trip.' });
/** Enough after the folded item that the timeline, at its end, shows none of it. */
const notices = Array.from({ length: 12 }, (_, index) => item({ id: `n${index + 1}`, kind: 'notice', title: `Notice ${index + 1}`, body: [prose(LONG)] }));

/** The feed opened at an address of `which`, or of a block of it; a write, an unfold among them, fails the test. */
async function openedAt(which: TimelineItem, block: string | null) {
  const { item: box, topOf } = await feedOf({ data: timeline([opening, which, ...notices]), address: { item: which.id, block, press: undefined } });
  return { root: box(which.id), topOf };
}

test('the address of a folded item’s block goes to its box and flashes it, the block under the cut', async () => {
  const trip = inline({ body: [...section('Which tent?', TENT), ...section('Where do we pitch?', PITCH)], folded: true });
  const { root, topOf } = await openedAt(trip, PITCH.id);

  await expect.element(root).toHaveAttribute('data-folded', 'true');
  await expect.element(root).toHaveClass('flash');
  await expect.element(root).toBeInViewport({ ratio: 1 });
  await expect.poll(() => topOf(root)).toBe(ITEM_MARGIN);
  await expect.element(root.css(`[data-block-id="${PITCH.id}"]`)).not.toHaveClass('flash');
});

test('on a phone, a folded item’s address goes to it folded, its top at the top of the view, and flashes it, as off a phone', async () => {
  await page.viewport(390, 844);
  const { root, topOf } = await openedAt(item({ body: [{ type: 'block', block: TENT }], folded: true }), null);

  await expect.element(root).toHaveAttribute('data-folded', 'true');
  await expect.element(root).toHaveClass('flash');
  await expect.poll(() => Math.abs(topOf(root) - ITEM_MARGIN * PHONE_ZOOM)).toBeLessThanOrEqual(1);
});
