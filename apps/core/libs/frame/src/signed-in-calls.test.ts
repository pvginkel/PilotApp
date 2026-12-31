/**
 * What a page's calls do as their sign-in runs out (signed-in-calls.ts). The answers here are words of the test's own,
 * which it judges itself: what the servers say, and how a request is sent again with its body, is proven with the real
 * ones, by Core's browser suite (apps/core/frontend/tests/shell/late-calls.spec.ts).
 */

import { expect, test, vi } from 'vitest';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { signedInCalls, type SignedInCalls, type Verdict } from './signed-in-calls';

/** The calls of a page on a stopped clock, each asking for a renewal the test's to answer. */
function calls() {
  stopClock('2026-05-04T10:00:00Z');
  const asked: ((renewed: boolean) => void)[] = [];
  return {
    calls: signedInCalls(() => new Promise<boolean>((resolve) => asked.push(resolve))),
    /** How often a renewal was asked for. */
    asked: () => asked.length,
    /** What comes of the last asking. */
    answer: async (renewed: boolean) => {
      asked.at(-1)!(renewed);
      await advance(0);
    },
  };
}

type Answer = 'late' | 'unchecked' | 'done';

const VERDICTS: Record<Answer, Verdict> = { late: 'run out', unchecked: 'not checked yet', done: 'answered' };

/** A call that is answered so, one answer for each time it is sent; what came of it, once it has. */
function callOf({ call }: SignedInCalls, ...answers: Answer[]) {
  const send = vi.fn(async () => answers.shift()!);
  const ended = vi.fn();
  void call(send, async (answer) => VERDICTS[answer]).then(ended);
  return { sent: () => send.mock.calls.length, ended: () => ended.mock.calls.flat() };
}

test('A call that is answered asks for no renewal, whatever the answer', async () => {
  const { calls: page, asked } = calls();
  const call = callOf(page, 'done');
  await advance(0);
  expect([call.sent(), call.ended(), asked()]).toEqual([1, ['done'], 0]);
});

test('One that came too late waits for the renewal and is sent once more', async () => {
  const { calls: page, asked, answer } = calls();
  const call = callOf(page, 'late', 'done');
  await advance(0);
  expect([call.sent(), call.ended(), asked()]).toEqual([1, [], 1]);

  await answer(true);
  expect([call.sent(), call.ended(), asked()]).toEqual([2, ['done'], 1]);
});

test('It is sent twice at the most: turned down again, it ends so', async () => {
  const { calls: page, asked, answer } = calls();
  const call = callOf(page, 'late', 'late', 'done');
  await advance(0);
  await answer(true);
  expect([call.sent(), call.ended(), asked()]).toEqual([2, ['late'], 1]);
});

test('All that wait, a renewal that somebody else asks for among them, share the one', async () => {
  const { calls: page, asked, answer } = calls();
  const late = [callOf(page, 'late', 'done'), callOf(page, 'late', 'done')];
  await advance(0);
  const other = page.renew();
  late.push(callOf(page, 'late', 'done'));
  await advance(0);
  expect(asked()).toBe(1);

  await answer(true);
  expect(await other).toBe(true);
  expect(late.map((call) => call.ended())).toEqual([['done'], ['done'], ['done']]);
  expect(asked()).toBe(1);
  void page.renew();
  expect(asked()).toBe(2);
});

test('One that is turned down after a renewal that came while it was on its way needs no other', async () => {
  const { calls: page, asked, answer } = calls();
  let turnDown!: (answer: Answer) => void;
  const send = vi.fn<() => Promise<Answer>>(() => new Promise((resolve) => (turnDown = resolve)));
  const ended = vi.fn();
  void page.call(send, async (answer) => VERDICTS[answer]).then(ended);
  callOf(page, 'late', 'done');
  await advance(0);
  await answer(true);

  turnDown('late');
  await advance(0);
  expect([send.mock.calls.length, asked()]).toEqual([2, 1]);
  turnDown('done');
  await advance(0);
  expect(ended).toHaveBeenCalledWith('done');
});

test('Where the sign-in is over each ends with the answer it had, and is not sent again', async () => {
  const { calls: page, asked, answer } = calls();
  const late = [callOf(page, 'late', 'done'), callOf(page, 'late', 'done')];
  await advance(0);
  await answer(false);
  expect(late.map((call) => [call.sent(), call.ended()])).toEqual([[1, ['late']], [1, ['late']]]);
  expect(asked()).toBe(1);
});

test('One to a server that can’t check a sign-in yet is sent again after 1 s, 2 s, 4 s and from then on 5 s, with no renewal', async () => {
  const { calls: page, asked } = calls();
  const call = callOf(page, 'unchecked', 'unchecked', 'unchecked', 'unchecked', 'unchecked', 'done');
  await advance(0);
  for (const [index, wait] of [1_000, 2_000, 4_000, 5_000, 5_000].entries()) {
    await advance(wait - 1);
    expect(call.sent()).toBe(index + 1);
    await advance(1);
    expect(call.sent()).toBe(index + 2);
  }
  expect([call.ended(), asked()]).toEqual([['done'], 0]);
});
