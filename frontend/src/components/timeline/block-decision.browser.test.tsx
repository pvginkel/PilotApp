/** A decision's block in its item, from its choice to the answer the record holds (F19, F32.3). */

import { expect, test, vi } from 'vitest';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { held } from '@/testing/held';
import { boxOfItem } from '@/testing/item-box';
import { own } from '@/testing/own';
import { block, item, option } from '@/testing/timeline';
import { kept, writes } from '@/testing/writes';

const TENT = block({ options: [option('Dome', { text: 'up in five minutes', recommended: true }), option('Tunnel')] });
/** An open decision item of its own, whose choice no other test's block shows. */
const decision = (name: string) => item({ id: own(name), body: [{ type: 'block', block: TENT }] });

test('the option sent is filled while it saves, the others faded, Other among them, and nothing takes a press', async () => {
  const write = held();
  const answer = vi.fn<TimelineWrites['answer']>(() => write.promise.then(() => kept()));
  const asked = decision('saving');
  const { block: tent } = await boxOfItem(asked, { writes: writes({ answer }) });

  await tent.option('Tunnel').click();
  await tent.send.click();
  await expect.element(tent.option('Tunnel')).toHaveClass('chosen');
  await expect.element(tent.option('Tunnel')).toBeDisabled();
  await expect.element(tent.option('Dome')).toHaveClass('faded');
  await expect.element(tent.option('Dome')).toBeDisabled();
  await expect.element(tent.send).toBeDisabled();
  await expect.element(tent.other).toHaveClass('faded');
  await expect.element(tent.other).toBeDisabled();
  await expect.element(tent.other).toHaveTextContent('OtherSomething else');
  expect(answer.mock.calls).toEqual([[asked.id, 'D1', { answer: 'Tunnel', note: undefined }]]);
});
