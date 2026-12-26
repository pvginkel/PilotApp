/**
 * How a long text folds in the reader and how it comes whole (F165.5, F154.7), held with no page, the
 * modules being pure: the first lines each kind shows and what is past them; how long a result is said to
 * be; a text the server cut, with where the rest of it is had, and the whole put in its place, on a new
 * object for that call alone; and the line that says a conversation's texts come as they open. No browser,
 * no backend.
 */

import { expect, test } from '@playwright/test';
import { cutWords, type Reading } from '@/lib/dashboard/reader';
import { foldHeight, parted } from '@/lib/dashboard/reader-folds';
import { putOut, received, unwrapped, type CallTexts } from '@/lib/dashboard/reader-texts';
import { byCall, cutAt, isCut, whole, type PlacedBlock } from '@/lib/dashboard/reader-whole';

type Shown = CallTexts['sent'][number];
type Block = Shown['block'];

const at = '2026-11-12T08:31:04Z';
const shown = (block: Block, length: number | null = null): Shown => ({ block, length });
const texts = (more: Partial<CallTexts>): CallTexts => ({ call: 1, held: true, received: [], sent: [], after: [], ...more });
const tool = (input: Record<string, unknown>, given: string | null) => ({
  kind: 'tool_call' as const,
  at,
  tool: 'Read',
  tool_use_id: 'read:1',
  input,
  result: given === null ? null : { at, error: false, images: [], text: given },
  started: null,
  conversation: null,
});
const says = (text: string) => ({ kind: 'text' as const, at, text });

const lines = (count: number) => Array.from({ length: count }, (_, line) => `line ${line + 1}`).join('\n');
const FIRST = 'x'.repeat(1_500);

test('A text shows the first lines of its kind, six of a result, three of thinking and of an entry, and the rest is past its fold; one of no more is all in them', () => {
  expect(parted(lines(7), 'result')).toEqual([lines(6), 'line 7']);
  expect(parted(lines(6), 'result')).toEqual([lines(6), null]);
  expect(parted(lines(5), 'thinking')).toEqual([lines(3), 'line 4\nline 5']);
  expect(parted(`one\n\n\nfour`, 'entry')).toEqual(['one\n\n', 'four']);
  expect(parted('', 'entry')).toEqual(['', null]);
  expect((['result', 'thinking', 'entry', 'message'] as const).map(foldHeight)).toEqual([108, 63, 54, 192]);
});

test('A result says how long it is where it is more than it shows: its lines, or the characters of one the server cut, where it cut nothing else of the call’s', () => {
  const sizeOf = (sent: Shown) => received(texts({ sent: [sent] }), texts({}))[0];
  expect(sizeOf(shown(tool({}, `${lines(1_490)}\n`)))).toMatchObject({ size: '1,490 lines', cut: null });
  expect(sizeOf(shown(tool({}, `${lines(6)}\n\n`)))).toMatchObject({ size: null, text: lines(6) });
  expect(sizeOf(shown(tool({ file_path: 'notes.md' }, FIRST), 48_008))).toMatchObject({ size: '48,000 characters', text: `${FIRST} …` });
  expect(sizeOf(shown(tool({ content: FIRST }, FIRST), 48_000))).toMatchObject({ size: null });
});

test.describe('A text the server cut', () => {
  const place = { call: 1, part: 'sent' as const, index: 0 };

  test('says where the rest of it is had, a tool’s input and its result each by itself', () => {
    const input = texts({ sent: [shown(tool({ list: [FIRST.slice(700), { more: FIRST.slice(800) }] }, 'short'), 9_000)] });
    expect(putOut(input)).toMatchObject([{ kind: 'tool', cut: place }]);
    expect(received(input, texts({ call: 2 }))).toMatchObject([{ kind: 'result', text: 'short', cut: null }]);
    const result = texts({ sent: [shown(tool({ file_path: 'notes.md' }, FIRST), 9_000)] });
    expect(putOut(result)).toMatchObject([{ kind: 'tool', whole: 'file_path: notes.md', cut: null }]);
    expect(received(result, texts({ call: 2 }))).toMatchObject([{ kind: 'result', cut: place }]);
  });

  test('is cut still where it ended on blank lines, and is a command as it was typed where it was cut in one', () => {
    expect(putOut(texts({ sent: [shown(says(`${'x'.repeat(1_490)}${'\n'.repeat(10)}`), 9_000)] }))).toMatchObject([{ text: `${'x'.repeat(1_490)} …`, cut: place }]);
    expect(unwrapped('<command-message>chat</command-message>\n<command-name>/chat</command-name>\n<command-args>\nWhich spi …')).toBe('/chat Which spi …');
  });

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
    const call = texts({ sent: [shown(tool({ content: FIRST }, 'written'), 2_000)] });
    const early: PlacedBlock = { ...place, block: tool({ content: `${FIRST} and the end` }, null) };
    expect(whole(call, [early]).sent).toEqual(call.sent);
    expect(whole(call, [{ ...early, block: tool({ content: `${FIRST} and the end` }, 'written') }]).sent).toMatchObject([{ length: null }]);
  });

  test('is known by its place, and one that the conversation holds whole, or no more, is not', () => {
    const calls = [texts({ call: 4 }), texts({ sent: [shown(says(FIRST), 2_000), shown(says('short'))] })];
    expect([place, { ...place, index: 1 }, { ...place, index: 2 }, { ...place, part: 'after' as const }, { ...place, call: 9 }].map((each) => cutAt(calls, each))).toEqual([true, false, false, false, false]);
  });
});

test('A conversation of more text than comes at once says so and how much there is; any other says nothing', () => {
  const reading = (all: boolean | null, characters: number | null) => ({ whole: all, characters }) as Reading;
  expect(cutWords(reading(false, 2_345_678))).toBe('It holds 2.3 million characters: a long block loads the rest of its text as it opens');
  expect([cutWords(reading(true, 1_999_999)), cutWords(reading(null, null))]).toEqual([null, null]);
});
