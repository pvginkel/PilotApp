/** An item's document as it opens in its tab: its head, its body and its foot by how the item stands (F28). */

import { expect, test } from 'vitest';
import { DEFERRED } from '@/hooks/use-timeline';
import { formatTime } from '@/lib/utils/time-format';
import { documentOf, sheetOf } from '@/testing/sheet';
import { block, done, PILOT } from '@/testing/timeline';

test('a document Pilot settled and marked Done names Pilot in its foot', async () => {
  const deferred = block({ answer: DEFERRED, deferral: { to: 'pitch', title: 'Pick the pitch' }, by: PILOT, at: '2026-10-20T09:00:00Z' });
  const data = documentOf({ body: [{ type: 'block', block: deferred }], done: done({ at: '2026-10-20T09:20:00Z', cause: 'settled', by: PILOT }) });
  const { screen, block: at } = await sheetOf({ data });
  await expect.element(screen.getByTestId('overlay.done')).toHaveTextContent(`Done · ${formatTime('2026-10-20T09:20:00Z', 'stamp')} · Pilot`);
  await expect.element(at('D1').deferred).toBeVisible();
});
