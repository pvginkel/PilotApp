/** The Table presentation as it is drawn (rows-table.tsx; F163.3), its columns table.test.ts's: a row's name, and its time under it where the By's values have one. */

import { createRef } from 'react';
import { afterEach, expect, test, vi } from 'vitest';
import { RowsTable } from '@/components/dashboard/rows-table';
import { boxOf, textsOf } from '@/testing/boxes';
import { Dash } from '@/testing/dash';
import { answered, answerOf, headsOf, row } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

afterEach(() => {
  vi.useRealTimers();
});

test('by a timed part reads each row’s name and its time under it', async () => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-11-26T12:00:00Z') });
  const rows = answerOf(
    [answered('cost.sum', 'Cost')],
    [
      row('s1', '#2 Tidy the ride notes', [1.18], { at: '2026-11-07T08:52:00Z' }),
      row('s2', '#2 Sort the spices', [0.86], { at: '2026-10-24T22:05:00Z' }),
      row('s3', 'Project chat', [0.25], { at: '2025-12-31T23:30:00Z' }),
    ],
  );
  const screen = await mount(
    <Dash>
      <RowsTable rows={rows} heads={headsOf(rows)} scrollRef={createRef()} />
    </Dash>,
  );
  const [labels, times] = [screen.getByTestId('dashboard.table.row.label'), screen.getByTestId('dashboard.table.row.at')];
  await expect.element(labels).toHaveLength(3);
  expect(textsOf(labels)).toEqual(['#2 Tidy the ride notes', '#2 Sort the spices', 'Project chat']);
  // In the engine's zone, Amsterdam's.
  expect(textsOf(times)).toEqual(['7 Nov 09:52', '25 Oct 00:05', '1 Jan 00:30']);
  for (const [index, time] of times.all().entries()) expect(boxOf(time).top).toBeGreaterThanOrEqual(boxOf(labels.nth(index)).bottom);
});
