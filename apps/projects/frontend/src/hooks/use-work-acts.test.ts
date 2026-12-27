/** When a job of Pilot's offers Retry (F59.1, D078); its press is tests/timeline/jobs.spec.ts's. */

import { expect, test } from 'vitest';
import { offersRetry } from '@/hooks/use-work-acts';
import { work } from '@/testing/timeline';

test('a job dead at the quota wall offers no Retry while its nudge is owed, nor as the nudge carries it on, nor once that turn ended', () => {
  const setup = work({ pilots_own: true, setup: true, state: 'failed', error: 'You’ve hit your weekly limit' });
  expect(offersRetry(setup)).toBe(true);
  expect(offersRetry({ ...setup, nudge_owed: true })).toBe(false);
  expect(offersRetry({ ...setup, state: 'running', error: null })).toBe(false);
  expect(offersRetry({ ...setup, state: 'idle', error: null })).toBe(false);
});
