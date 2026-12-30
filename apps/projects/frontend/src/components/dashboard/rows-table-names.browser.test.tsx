/** A row's name in the Table presentation (rows-table.tsx) where its value has none of its own: a sitting's the moment it began, in the answer's zone (describe.ts). */

import { expect, test } from 'vitest';
import { readState } from '@/lib/dashboard/state';
import { textsOf } from 'pilot-ui/testing/boxes';
import { ViewOn } from '@/testing/dash';
import { answered, answerOf, row } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

test('a sitting is named in the table by the moment it began, in the answer’s zone', async () => {
  const answer = answerOf([answered('cost.sum', 'Cost')], [row('2020-10-30T09:46:10Z', null, [1.18])], { by: { key: 'sitting', label: 'Sitting', group: 'part' } });
  const screen = await mount(<ViewOn state={readState('t=all&by=sitting&p=table&m=cost.sum')} answer={answer} />);
  const labels = screen.getByTestId('dashboard.table.row.label');
  await expect.element(labels).toBeVisible();
  expect(textsOf(labels)).toEqual(['30 Oct 2020 10:46']);
});
