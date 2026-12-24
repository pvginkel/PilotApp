/** A place in the dashboard's address, read off its hash (F160.4). */

import { expect, test } from 'vitest';
import { placeOf } from '@/lib/dashboard/address';

test('a dashboard address names its tab and its state, a link no tab', () => {
  expect(placeOf('#dash')).toEqual({ tab: null, state: null });
  expect(placeOf('#dash/t1')).toEqual({ tab: 't1', state: null });
  expect(placeOf('#dash/t1/t=qw&by=project')).toEqual({ tab: 't1', state: 't=qw&by=project' });
  expect(placeOf('#dash/t=qw&by=project')).toEqual({ tab: null, state: 't=qw&by=project' });
  expect(placeOf('#dash/t1/t=qw&c=repo:org%2Fname')).toEqual({ tab: 't1', state: 't=qw&c=repo:org%2Fname' });
});
