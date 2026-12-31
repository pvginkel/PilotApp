/** When a page's calls say that the connection is slow (slow-calls.ts; F149). */

import { expect, test } from 'vitest';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { callTimes } from './slow-calls';

/** The calls of a page on a stopped clock, each the test's to answer. */
function calls() {
  stopClock('2026-05-04T10:00:00Z', { performance: true });
  const { timed, slow } = callTimes();
  const told: boolean[] = [];
  slow.onChange(() => told.push(slow.read()));
  const call = () => {
    let answer!: (said: string) => void;
    let fail!: (error: Error) => void;
    const answered = timed(
      new Promise<string>((resolve, reject) => {
        answer = resolve;
        fail = reject;
      }),
    );
    return { answered, answer, fail };
  };
  return { call, slow, told };
}

test('A call that is under way for 8 seconds is slow, until it is answered, and its answer is as it came', async () => {
  const { call, slow, told } = calls();
  const { answered, answer } = call();
  await advance(7999);
  expect(slow.read()).toBe(false);
  await advance(1);
  expect(slow.read()).toBe(true);

  answer('three ships');
  expect(await answered).toBe('three ships');
  expect(told).toEqual([true, false]);
});

test('One that fails is under way no longer, and fails as it did', async () => {
  const { call, told } = calls();
  const { answered, fail } = call();
  await advance(8000);
  fail(new Error('The line is down'));
  await expect(answered).rejects.toThrow('The line is down');
  expect(told).toEqual([true, false]);
});

test('Of several each is timed from when it was sent', async () => {
  const { call, slow, told } = calls();
  const first = call();
  await advance(5000);
  const second = call();
  await advance(1000);
  first.answer('');
  await first.answered;
  await advance(6999);
  expect(told).toEqual([]);
  await advance(1);
  expect(slow.read()).toBe(true);

  // One that is sent now is not slow by it, and the connection is until the slow one is answered.
  const third = call();
  second.answer('');
  await second.answered;
  expect(slow.read()).toBe(false);
  third.answer('');
  await third.answered;
  await advance(60_000);
  expect(told).toEqual([true, false]);
});
