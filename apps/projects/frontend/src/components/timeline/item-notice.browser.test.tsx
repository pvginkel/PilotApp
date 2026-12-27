/**
 * A notice (F23), an item of its text and its one button, Read, the app's own state (F23.1): no Other,
 * beside its kind's fold, the link icon and Discuss (F17.3); read, it is its line, its title alone.
 * Its Read while the write waits is read.browser.test.tsx's, and that a Read reaches the record and
 * Undo takes it back tests/timeline/undo.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { boxOfItem } from '@/testing/item-box';
import { ADA } from '@/testing/on-timeline';
import { done, item, prose } from '@/testing/timeline';
import { writes } from '@/testing/writes';

test('a notice is its text and Read, no Other; Read marks it, its line then its title alone', async () => {
  const onRead = vi.fn<TimelineWrites['read']>(() => Promise.resolve());
  const storm = item({ kind: 'notice', title: 'Storm tonight', body: [prose('Tie the tent down.')] });
  const folds = { fold: vi.fn(), unfold: vi.fn(), archived: false, pressedOn: () => false, busy: () => false };
  const { root, kind, text, read, redraw } = await boxOfItem(storm, { writes: writes({ read: onRead }), folds });

  await expect.element(kind).toHaveTextContent('Notice');
  await expect.element(text).toHaveTextContent('Tie the tent down.');
  await expect.element(read).toHaveTextContent('Read');
  await expect.element(read).toHaveClass('btn-primary');
  // Its kind's fold, the link icon, Discuss and Read.
  await expect.element(root.css('button')).toHaveLength(4);
  await expect.element(root.getByTestId('timeline.item.link')).toHaveAccessibleName('Copy the link');
  await expect.element(root.getByTestId('timeline.item.discuss')).toHaveAccessibleName('Discuss');

  await read.click();
  expect(onRead.mock.calls).toEqual([[storm.id]]);
  await redraw({ ...storm, done: done({ cause: 'marked', by: ADA, undo: true }) });
  await expect.element(root).toHaveAttribute('data-state', 'done');
  await expect.element(root.getByTestId('timeline.line.title')).toHaveTextContent('Storm tonight');
  expect(root.getByTestId('timeline.line.said').query()).toBeNull();
});
