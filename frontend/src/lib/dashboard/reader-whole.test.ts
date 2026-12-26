/**
 * A text the server cut, as it comes whole (F154.7): the whole put in its place, on a new object for that
 * call alone, and which place holds one that is cut. Where the rest of it is had is reader-texts.test.ts's.
 */

import { describe, expect, test } from 'vitest';
import { byCall, cutAt, isCut, whole, type PlacedBlock } from '@/lib/dashboard/reader-whole';
import { FIRST, readBlock, shown, texts } from '@/testing/reader';

const at = '2026-11-12T08:31:04Z';
const says = (text: string) => ({ kind: 'text' as const, at, text });

describe('A text the server cut', () => {
  const place = { call: 1, part: 'sent' as const, index: 0 };

  test('has the whole put in its place, on a new object that stays the same for the same blocks; a call with none of its own is as it was', () => {
    const call = texts({ received: [shown({ kind: 'user', at, writer: 'brief', person: null, text: 'Sort them' })], sent: [shown(says('I look.')), shown(says(FIRST), 2_000)] });
    const all: PlacedBlock = { call: 1, part: 'sent', index: 1, block: says(`${FIRST} and the end`) };
    const blocks = byCall([all, { ...all, call: 2 }]);
    const filled = whole(call, blocks.get(1));
    expect(filled).toMatchObject({ received: call.received, sent: [call.sent[0], { block: { text: `${FIRST} and the end` }, length: null }] });
    expect(filled.received).toBe(call.received);
    expect([isCut(call), isCut(filled)]).toEqual([true, false]);
    expect(whole(call, byCall([all]).get(1))).toBe(filled);
    expect(whole(call, [{ ...all }])).not.toBe(filled);
    expect(whole(call, blocks.get(3))).toBe(call);
  });

  test('stands as it is where the whole was read before the tool’s result had come', () => {
    const call = texts({ sent: [shown(readBlock({ content: FIRST }, 'written'), 2_000)] });
    const early: PlacedBlock = { ...place, block: readBlock({ content: `${FIRST} and the end` }, null) };
    expect(whole(call, [early]).sent).toEqual(call.sent);
    expect(whole(call, [{ ...early, block: readBlock({ content: `${FIRST} and the end` }, 'written') }]).sent).toMatchObject([{ length: null }]);
  });

  test('is known by its place, and one that the conversation holds whole, or no more, is not', () => {
    const calls = [texts({ call: 4 }), texts({ sent: [shown(says(FIRST), 2_000), shown(says('short'))] })];
    expect([place, { ...place, index: 1 }, { ...place, index: 2 }, { ...place, part: 'after' as const }, { ...place, call: 9 }].map((each) => cutAt(calls, each))).toEqual([true, false, false, false, false]);
  });
});
