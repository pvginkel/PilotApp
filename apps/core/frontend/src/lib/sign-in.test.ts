/**
 * The page's sign-in (sign-in.ts): when it is renewed, and what a call does with each answer. The answers
 * here are words of the test's own, which it judges itself: what the servers say is theirs to prove, and
 * how the page takes it from them tests/shell/sign-in.spec.ts's. When the page looks is
 * awake.browser.test.ts's.
 */

import { describe, expect, test, vi } from 'vitest';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { SignIn, type Renewal, type Verdict } from '@/lib/sign-in';

const START = Date.parse('2026-05-04T10:00:00Z');
/** So many seconds after the start, by the date. */
const after = (seconds: number) => START + seconds * 1000;

const RENEWED: Renewal = { renewIn: 240 };

/** A sign-in on a stopped clock, each asking for a renewal the test's to settle, in turn. */
function signInOf() {
  stopClock(START);
  const asked: ((renewal: Renewal) => void)[] = [];
  const leave = vi.fn();
  const signIn = new SignIn(() => new Promise<Renewal>((resolve) => asked.push(resolve)), leave);
  return {
    signIn,
    leave,
    /** How often a renewal was asked for. */
    asked: () => asked.length,
    /** What comes of the last asking, and of all that waited for it. */
    settle: async (renewal: Renewal) => {
      asked.at(-1)!(renewal);
      await advance(0);
    },
  };
}

type Answer = 'late' | 'unchecked' | 'done';

const VERDICTS: Record<Answer, Verdict> = { late: 'run out', unchecked: 'not checked yet', done: 'answered' };

/** A call that is answered so, one answer for each time it is sent; what came of it, once it has. */
function callOf(signIn: SignIn, ...answers: Answer[]) {
  const send = vi.fn(async () => answers.shift()!);
  const ended = vi.fn();
  void signIn.call(send, async (answer) => VERDICTS[answer]).then(ended);
  return { sent: () => send.mock.calls.length, ended: () => ended.mock.calls.flat() };
}

describe('A call', () => {
  test('that is answered asks for no renewal, whatever the answer', async () => {
    const { signIn, asked } = signInOf();
    const call = callOf(signIn, 'done');
    await advance(0);
    expect([call.sent(), call.ended(), asked()]).toEqual([1, ['done'], 0]);
  });

  test('that came too late waits for the renewal and is sent once more', async () => {
    const { signIn, asked, settle, leave } = signInOf();
    const call = callOf(signIn, 'late', 'done');
    await advance(0);
    expect([call.sent(), call.ended(), asked()]).toEqual([1, [], 1]);

    await settle(RENEWED);
    expect([call.sent(), call.ended(), asked()]).toEqual([2, ['done'], 1]);
    expect(leave).not.toHaveBeenCalled();
  });

  test('is sent twice at the most: turned down again, it ends so, and nobody is sent to sign in', async () => {
    const { signIn, asked, settle, leave } = signInOf();
    const call = callOf(signIn, 'late', 'late', 'done');
    await advance(0);
    await settle(RENEWED);
    expect([call.sent(), call.ended(), asked()]).toEqual([2, ['late'], 1]);
    expect(leave).not.toHaveBeenCalled();
  });

  test('waits for the renewal that others wait for', async () => {
    const { signIn, asked, settle } = signInOf();
    const calls = [callOf(signIn, 'late', 'done'), callOf(signIn, 'late', 'done')];
    await advance(0);
    calls.push(callOf(signIn, 'late', 'done'));
    await advance(0);
    expect(asked()).toBe(1);

    await settle(RENEWED);
    expect(calls.map((call) => call.ended())).toEqual([['done'], ['done'], ['done']]);
    expect(asked()).toBe(1);
  });

  test('turned down after a renewal that came while it was on its way needs no other', async () => {
    const { signIn, asked, settle } = signInOf();
    let turnDown!: (answer: Answer) => void;
    const send = vi.fn<() => Promise<Answer>>(() => new Promise((resolve) => (turnDown = resolve)));
    const ended = vi.fn();
    void signIn.call(send, async (answer) => VERDICTS[answer]).then(ended);
    callOf(signIn, 'late', 'done');
    await advance(0);
    await settle(RENEWED);

    turnDown('late');
    await advance(0);
    expect([send.mock.calls.length, asked()]).toEqual([2, 1]);
    turnDown('done');
    await advance(0);
    expect(ended).toHaveBeenCalledWith('done');
  });

  test('after a refusal ends with the answer it had, and the page is led to sign in, once for all who waited', async () => {
    const { signIn, asked, settle, leave } = signInOf();
    const calls = [callOf(signIn, 'late', 'done'), callOf(signIn, 'late', 'done')];
    await advance(0);
    await settle('refused');
    expect(calls.map((call) => [call.sent(), call.ended()])).toEqual([[1, ['late']], [1, ['late']]]);
    expect(leave).toHaveBeenCalledTimes(1);
    expect(asked()).toBe(1);
  });

  test('waits for as long as no answer comes, asked for again after 1 s, 2 s, 4 s and from then on 5 s, and goes on by itself', async () => {
    const { signIn, asked, settle, leave } = signInOf();
    const call = callOf(signIn, 'late', 'done');
    await advance(0);
    for (const [index, wait] of [1_000, 2_000, 4_000, 5_000, 5_000].entries()) {
      await settle('unanswered');
      await advance(wait - 1);
      expect(asked()).toBe(index + 1);
      await advance(1);
      expect(asked()).toBe(index + 2);
    }
    expect([call.sent(), call.ended()]).toEqual([1, []]);

    await settle(RENEWED);
    expect([call.sent(), call.ended()]).toEqual([2, ['done']]);
    expect(leave).not.toHaveBeenCalled();
  });

  test('to a server that can’t check a sign-in yet is sent again until it can, with no renewal', async () => {
    const { signIn, asked } = signInOf();
    const call = callOf(signIn, 'unchecked', 'unchecked', 'done');
    await advance(0);
    await advance(999);
    expect(call.sent()).toBe(1);
    await advance(1);
    await advance(2_000);
    expect([call.sent(), call.ended(), asked()]).toEqual([3, ['done'], 0]);
  });
});

describe('A sign-in', () => {
  test('is renewed by the date that is due, and next by the one that the renewal says', async () => {
    const { signIn, asked, settle } = signInOf();
    signIn.renewDueBy(after(1e9));
    expect(asked()).toBe(0);

    signIn.dueIn(60);
    signIn.renewDueBy(after(59.999));
    expect(asked()).toBe(0);
    signIn.renewDueBy(after(60));
    signIn.renewDueBy(after(60));
    expect(asked()).toBe(1);

    await advance(60_000);
    await settle(RENEWED);
    signIn.renewDueBy(after(299.999));
    expect(asked()).toBe(1);
    signIn.renewDueBy(after(300));
    expect(asked()).toBe(2);
  });

  test('of which nothing is left to wait for is renewed at once', () => {
    const { signIn, asked } = signInOf();
    signIn.dueIn(0);
    expect(asked()).toBe(1);
  });

  test('that is renewed with nothing left to wait for is asked for no more than once until the page looks again', async () => {
    const { signIn, asked, settle } = signInOf();
    signIn.dueIn(0);
    await settle({ renewIn: 0 });
    expect(asked()).toBe(1);
    signIn.renewDueBy(after(5));
    expect(asked()).toBe(2);
  });

  test('that never runs out is never renewed', () => {
    const { signIn, asked } = signInOf();
    signIn.dueIn(null);
    signIn.renewDueBy(after(1e9));
    expect(asked()).toBe(0);
  });

  test('that is over leads to sign in once, however often the page looks on its way there; a call that comes too late asks anew', async () => {
    const { signIn, asked, settle, leave } = signInOf();
    signIn.dueIn(0);
    await settle('refused');
    signIn.renewDueBy(after(5));
    signIn.renewDueBy(after(10));
    expect([asked(), leave.mock.calls.length]).toEqual([1, 1]);

    // As on a page that Back brought out of the browser's memory.
    const call = callOf(signIn, 'late');
    await advance(0);
    await settle('refused');
    expect([asked(), leave.mock.calls.length, call.ended()]).toEqual([2, 2, ['late']]);
  });
});
