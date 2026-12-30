/** The line of a document its run's Cancel closed (F13.1, F28.9): its kind's icon in the time's grey with a small cross at its foot, and no Undo. */

import { expect, test } from 'vitest';
import { cssColour } from 'pilot-ui/testing/colours';
import { lineOf } from '@/testing/item-line';
import { ADA } from '@/testing/on-timeline';
import { block, done, item } from '@/testing/timeline';

test('a cancelled document’s line leads with the cancelled mark, its kind’s icon in the time’s grey, a cross at its foot, and has no Undo', async () => {
  const { root, icon, time, undo } = await lineOf(
    item({ kind: 'question', title: 'Which token goes first?', body: [{ type: 'block', block: block({ id: 'Q1', kind: 'question' }) }], done: done({ cause: 'cancelled', by: ADA }) }),
  );
  const colour = getComputedStyle(icon.element()).color;

  await expect.element(root).toHaveAttribute('data-state', 'done');
  await expect.element(icon).toHaveAttribute('title', 'Cancelled');
  await expect.element(icon).toHaveClass('kind-icon cancelled', { exact: true });
  await expect.element(icon.css('g[mask] > svg')).toHaveClass('lucide-message-circle-question');
  await expect.element(icon.css('svg.icon > path')).toHaveAttribute('d', 'm15 15 7 7M22 15l-7 7');
  expect(colour).toBe(getComputedStyle(time.element()).color);
  expect(colour).not.toBe(cssColour('hsl(var(--primary))'));
  expect(undo.query()).toBeNull();
});
