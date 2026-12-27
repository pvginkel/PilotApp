/** The room a row by Call keeps after its label for the transcript's sign (F165.2). */

import { expect, test } from 'vitest';
import { layOut } from '@/lib/dashboard/rows-layout';
import { answered, answerOf, row } from '@/testing/dashboard';

test('A row by Call keeps room after its label for the transcript’s sign, at rest and under the pointer; the row of the stand-ins has none', () => {
  const measure = (text: string) => text.length * 5;
  const call = (key: number | null, label: string, conversation: string | null) => row('', label, [1], { key, conversation });
  const rows = answerOf([answered('cost.sum', 'Cost')], [call(7, 'Call 7', 'c1'), call(8, 'Call 8 of a conversation with a name far longer than its room', 'c1'), call(null, '(Estimate: no transcript)', null)], { by: { key: 'call', label: 'Call', group: 'part' } });
  const { rows: lines, itemsX } = layOut(rows, { width: 700, relative: false, all: false, measure, names: ['Cost'], ringOf: () => null });
  const [short, long, none] = lines;
  expect(short.transcript).toMatchObject({ rest: 6 + measure('Call 7') + 4, hover: 6 + measure('Call 7') + 4 });
  expect(long.label).toMatch(/…$/);
  expect(long.hover.length).toBeLessThan(long.label.length);
  expect(long.transcript!.rest).toBe(6 + measure(long.label) + 4);
  expect(long.transcript!.hover + 12).toBeLessThanOrEqual(itemsX - 4);
  expect(none.transcript).toBeNull();
});
