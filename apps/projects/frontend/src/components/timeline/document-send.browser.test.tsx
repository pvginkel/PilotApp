/**
 * An inline document's *Send answers*, its Done (F24.3, F32.5): at once where it has no block, and
 * where a block stands unanswered that has a recommendation, over a dialog that lists each with
 * what Done records for it. What the record then holds is tests/timeline/document.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import { textsOf } from 'pilot-ui/testing/boxes';
import { documentIn, inline, trip, VAN } from '@/testing/document';
import { boxOfItem } from '@/testing/item-box';
import { ADA } from '@/testing/on-timeline';
import { prose } from '@/testing/timeline';
import { writes } from '@/testing/writes';

test('a document with no block stands with an empty segment bar beside Send answers, which sends it at once', async () => {
  const packing = inline({ title: 'Packing', body: [prose('We pack light this time.')] });
  const send = vi.fn(() => Promise.resolve());
  const { screen, root } = await boxOfItem(packing, { writes: writes({ send }) });
  const { text, bar, send: button } = documentIn(root);

  await expect.element(text).toHaveTextContent('We pack light this time.');
  await expect.element(bar).toBeEmptyDOMElement();
  await expect.element(button).toBeEnabled();
  await button.click();
  expect(send.mock.calls).toEqual([[packing.id]]);
  expect(screen.getByTestId('timeline.send-dialog').query()).toBeNull();
});

test('Send answers lists the unanswered recommended blocks in a dialog, the focus on Cancel, which leaves them as they were', async () => {
  // An action's Done is an answer.
  const packed = inline({ body: trip({ van: { ...VAN, done: '2026-10-20T09:20:00Z', by: ADA, at: '2026-10-20T09:20:00Z' } }) });
  const { screen, root } = await boxOfItem(packed);
  const { unsent, send } = documentIn(root);
  const dialog = screen.getByTestId('timeline.send-dialog');
  const [lines, cancel, confirm] = ['line', 'cancel', 'confirm'].map((part) => screen.getByTestId(`timeline.send-dialog.${part}`));

  await expect.element(unsent).toBeVisible();
  await expect.element(send).toBeEnabled();
  await send.click();
  await expect.element(dialog).toBeVisible();
  expect(textsOf(lines)).toEqual(['Which tent? · Dome', 'Where do we pitch? · Lake Garda']);
  await expect.element(confirm).toHaveTextContent('Confirm');
  await expect.element(cancel).toHaveFocus();

  // Nothing is written: a write here fails the test.
  await cancel.click();
  await expect.element(dialog).not.toBeInTheDocument();
  await expect.element(root).toHaveAttribute('data-state', 'open');
});
