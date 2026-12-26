/**
 * What stands under a call in the reader (F165.4): what came in since the call before, its tools' results on
 * the call they came in with, in time order, the images with what they stood in, an interruption by itself
 * and the harness's lines together, last; who sent a message; what the call put out; a terminal's codes and
 * Claude Code's wrappers left out of a text, how long a result is said to be, and a cut one's end, with
 * where the rest of it is had (F154.7); and what a call did and which of its tools failed, for the rail and
 * the bar. A tool call in words is tool-words.test.ts's.
 */

import { describe, expect, test } from 'vitest';
import { signsOf, wrongsOf, type CallColumns } from '@/lib/dashboard/reader';
import { cleaned, didWords, failedTools, followed, putOut, received, senderWords, unwrapped, type CallTexts } from '@/lib/dashboard/reader-texts';
import { callOf, FIRST, lines, readBlock, shown, texts } from '@/testing/reader';

type Shown = CallTexts['sent'][number];
type Block = Shown['block'];
type Person = Extract<Block, { kind: 'user' }>['person'];

const at = (second: number) => `2026-11-12T08:31:${String(second).padStart(2, '0')}Z`;

const user = (second: number, writer: 'person' | 'brief' | 'parent' | 'notice' | 'unknown', text: string, person: Person = null): Shown => shown({ kind: 'user', at: at(second), writer, person, text });
const result = (second: number, text: string, more: { error?: boolean; images?: { media_type: string; size: number }[] } = {}) => ({ at: at(second), error: false, images: [], text, ...more });
const tool = (name: string, input: Record<string, unknown>, held: ReturnType<typeof result> | null = null, conversation: string | null = null): Shown =>
  shown({ kind: 'tool_call', at: at(1), tool: name, tool_use_id: `${name}:1`, input, result: held, started: null, conversation });

describe('What came in with a call', () => {
  test('is its messages and the results of the tools the call before it called, in time order, a result at a message’s own time first, each under what its call was given', () => {
    const before = texts({ sent: [tool('Bash', { command: 'make test' }, result(9, 'two failed', { error: true })), tool('Read', { file_path: 'notes.md' }, result(4, 'the notes'))] });
    const own = texts({ received: [user(6, 'person', 'Which first?'), user(9, 'brief', 'Carry on.')] });
    expect(received(before, own).map((came) => (came.kind === 'result' ? [came.tool, came.given, came.error, came.text] : came.kind === 'message' ? [came.sender, came.text] : came.kind))).toEqual([
      ['Read', 'notes.md', false, 'the notes'],
      [null, 'Which first?'],
      ['Bash', 'make test', true, 'two failed'],
      ['Pilot or a script', 'Carry on.'],
    ]);
  });

  test('is told of each call as its texts come: nothing of a call before it that has not come, its results alone of one the reading does not hold; a tool with no result has none', () => {
    const own = texts({ received: [user(6, 'person', 'Which first?')] });
    expect(received(undefined, own).map(({ kind }) => kind)).toEqual(['message']);
    const before = texts({ sent: [tool('Read', { file_path: 'notes.md' }, result(4, 'the notes')), tool('Bash', { command: 'sleep 9' })] });
    expect(received(before, texts({ held: false })).map(({ kind }) => kind)).toEqual(['result']);
  });

  test('keeps the key of a message and of a result whatever else comes, so that what stands is not drawn anew', () => {
    const own = texts({ received: [user(6, 'person', 'Which first?')] });
    const before = texts({ sent: [tool('Read', { file_path: 'notes.md' }, result(4, 'the notes'))] });
    const [alone, both] = [received(undefined, own), received(before, own)].map((came) => came.map(({ key }) => key));
    expect(both).toHaveLength(2);
    expect(both).toContain(alone[0]);
    expect(new Set(both).size).toBe(2);
  });

  test('has an image with the message it came in, or the result, or the notice, by what it was and its size', () => {
    const picture = { media_type: 'image/png', size: 4_096 };
    const image = shown({ kind: 'image', at: at(6), ...picture });
    const before = texts({ sent: [tool('Read', { file_path: 'pot.png' }, result(4, '', { images: [picture] }))] });
    const own = texts({ received: [user(6, 'person', 'Look'), image, user(7, 'notice', 'A reminder'), image] });
    const [read, message, harness] = received(before, own);
    expect(read).toMatchObject({ kind: 'result', images: [picture] });
    expect(message).toMatchObject({ kind: 'message', text: 'Look', images: [picture] });
    expect(harness).toMatchObject({ kind: 'harness', entries: [{ title: 'Notice', images: [picture] }] });
  });

  test('has an interruption by itself, whoever the file says wrote it, and Claude Code’s own words where a response would stand, an error’s told as one', () => {
    const synthetic = (text: string) => shown({ kind: 'synthetic', at: at(9), text });
    const own = texts({
      received: [user(6, 'notice', '[Request interrupted by user]'), user(7, 'unknown', '[Request interrupted by user for tool use]\n'), synthetic('API Error: 529 overloaded'), synthetic('No response requested.')],
    });
    expect(received(undefined, own)).toMatchObject([
      { kind: 'interrupted', duringTool: false },
      { kind: 'interrupted', duringTool: true },
      { kind: 'said', text: 'API Error: 529 overloaded', failed: true },
      { kind: 'said', text: 'No response requested.', failed: false },
    ]);
  });

  test('ends on the harness’s lines, one line for them all, each kind named once and the rest past three counted, its notices among them', () => {
    const attachment = (type: string) => shown({ kind: 'attachment', at: at(2), type, text: `${type} text` });
    const system = (subtype: string | null, text: string | null) => shown({ kind: 'system', at: at(3), subtype, text });
    const own = texts({ received: [attachment('total_tokens_reminder'), attachment('date'), attachment('date'), user(6, 'person', 'Which first?'), user(7, 'notice', 'A task ended'), system(null, null)] });
    const came = received(undefined, own);
    expect(came.map(({ kind }) => kind)).toEqual(['message', 'harness']);
    expect(came[1]).toMatchObject({
      line: 'total tokens reminder, date, notice and 1 more',
      entries: [
        { title: 'Total tokens reminder', text: 'total_tokens_reminder text' },
        { title: 'Date' },
        { title: 'Date' },
        { title: 'Notice', text: 'A task ended' },
        { title: 'System line', text: '' },
      ],
    });
  });

  test('has a result that answers no call it holds under no more than that a tool gave it', () => {
    const own = texts({ received: [shown({ kind: 'tool_result', at: at(2), tool_use_id: 'x', error: false, text: 'late', images: [] })] });
    expect(received(undefined, own)).toMatchObject([{ kind: 'result', tool: 'Tool', given: '', text: 'late' }]);
  });

  test('of the last call is followed by its own tools’ results and what the file has after it', () => {
    const last = texts({ sent: [tool('Edit', { file_path: 'jars.md' }, result(4, 'done'))], after: [shown({ kind: 'system', at: at(6), subtype: 'stop_hook_summary', text: 'ran' })] });
    expect(followed(last)).toMatchObject([{ kind: 'result', tool: 'Edit', text: 'done' }, { kind: 'harness', line: 'stop hook summary' }]);
    expect(followed(texts({}))).toEqual([]);
  });
});

describe('A message', () => {
  test('says who sent it but where a person did', () => {
    expect((['person', 'brief', 'parent', 'unknown'] as const).map(senderWords)).toEqual([null, 'Pilot or a script', 'The agent that started it', 'Sender not recorded']);
  });

  test('has a command as it was typed and the output of one run at the prompt, without Claude Code’s wrappers, any other HTML kept as written', () => {
    expect(unwrapped('<command-message>chat</command-message>\n<command-name>/chat</command-name>\n<command-args>\nWhich spices?\n</command-args>')).toBe('/chat Which spices?');
    expect(unwrapped('<command-name>/clear</command-name>')).toBe('/clear');
    expect(unwrapped('<local-command-stdout>12 jars</local-command-stdout>')).toBe('12 jars');
    expect(unwrapped('<bash-input>ls</bash-input>')).toBe('ls');
    expect(unwrapped('Is <b>this</b> bold?')).toBe('Is <b>this</b> bold?');
  });

  test('of a person’s in one of Pilot’s chats is their words as Pilot keeps them, with who they are', () => {
    const ada = { handle: 'ada', name: 'Ada Example', initials: 'AE', avatar_slot: 1 };
    const own = texts({ received: [user(6, 'person', '/clear <command-name>x</command-name>', ada)] });
    expect(received(undefined, own)).toMatchObject([{ kind: 'message', sender: null, person: ada, text: '/clear <command-name>x</command-name>' }]);
  });
});

describe('A text', () => {
  const [ESC, BEL] = ['\u001b', '\u0007'];

  test('is without a terminal’s codes: a colour’s, a cursor’s, a link’s, a character set’s, and one the text was cut in', () => {
    expect(cleaned(`${ESC}[1;32mthree${ESC}[0m kept${ESC}[2K${ESC}[?25l`)).toBe('three kept');
    expect(cleaned(`${ESC}]8;;https://a.example${BEL}link${ESC}]8;;${ESC}\\ and${ESC}(B more${ESC}`)).toBe('link and more');
    expect(cleaned(`cut in one ${ESC}[38;5`)).toBe('cut in one ');
    expect(cleaned('an array[0m] and <b>')).toBe('an array[0m] and <b>');
  });

  test('the server cut ends on an ellipsis; one that stands whole beside a cut one, and one as long that was not cut, do not', () => {
    const [long, short] = ['x'.repeat(1_500), 'short'];
    const [says] = putOut(texts({ sent: [shown({ kind: 'text', at: at(1), text: long }, 2_000)] }));
    expect(says).toMatchObject({ text: `${long} …` });
    expect(putOut(texts({ sent: [shown({ kind: 'text', at: at(1), text: long })] }))).toMatchObject([{ text: long }]);
    const { block } = tool('Bash', { command: short }, result(4, long));
    const cut = texts({ sent: [shown(block, 2_000)] });
    expect(putOut(cut)).toMatchObject([{ whole: 'command: short' }]);
    expect(received(cut, texts({}))).toMatchObject([{ text: `${long} …` }]);
  });
});

test('A result says how long it is where it is more than it shows: its lines, or the characters of one the server cut, where it cut nothing else of the call’s', () => {
  const sizeOf = (sent: Shown) => received(texts({ sent: [sent] }), texts({}))[0];
  expect(sizeOf(shown(readBlock({}, `${lines(1_490)}\n`)))).toMatchObject({ size: '1,490 lines', cut: null });
  expect(sizeOf(shown(readBlock({}, `${lines(6)}\n\n`)))).toMatchObject({ size: null, text: lines(6) });
  expect(sizeOf(shown(readBlock({ file_path: 'notes.md' }, FIRST), 48_008))).toMatchObject({ size: '48,000 characters', text: `${FIRST} …` });
  expect(sizeOf(shown(readBlock({ content: FIRST }, FIRST), 48_000))).toMatchObject({ size: null });
});

describe('A text the server cut', () => {
  const place = { call: 1, part: 'sent' as const, index: 0 };

  test('says where the rest of it is had, a tool’s input and its result each by itself', () => {
    const input = texts({ sent: [shown(readBlock({ list: [FIRST.slice(700), { more: FIRST.slice(800) }] }, 'short'), 9_000)] });
    expect(putOut(input)).toMatchObject([{ kind: 'tool', cut: place }]);
    expect(received(input, texts({ call: 2 }))).toMatchObject([{ kind: 'result', text: 'short', cut: null }]);
    const result = texts({ sent: [shown(readBlock({ file_path: 'notes.md' }, FIRST), 9_000)] });
    expect(putOut(result)).toMatchObject([{ kind: 'tool', whole: 'file_path: notes.md', cut: null }]);
    expect(received(result, texts({ call: 2 }))).toMatchObject([{ kind: 'result', cut: place }]);
  });

  test('is cut still where it ended on blank lines, and is a command as it was typed where it was cut in one', () => {
    expect(putOut(texts({ sent: [shown({ kind: 'text', at: at(1), text: `${'x'.repeat(1_490)}${'\n'.repeat(10)}` }, 9_000)] }))).toMatchObject([{ text: `${'x'.repeat(1_490)} …`, cut: place }]);
    expect(unwrapped('<command-message>chat</command-message>\n<command-name>/chat</command-name>\n<command-args>\nWhich spi …')).toBe('/chat Which spi …');
  });
});

describe('What a call put out', () => {
  const thinking = (text: string) => shown({ kind: 'thinking', at: at(1), text });

  test('is its words, its thinking and its tool calls in order, one that started a sub-agent with its conversation', () => {
    const out = putOut(texts({ sent: [thinking('Hm.'), shown({ kind: 'text', at: at(1), text: 'I look.' }), tool('mcp__pilot__read_view', { state: 't=all', rows: 5 }), tool('Agent', { description: 'Count the jars', prompt: 'All of them' }, null, 'c2')] }));
    expect(out).toMatchObject([
      { kind: 'thinking', text: 'Hm.' },
      { kind: 'text', text: 'I look.' },
      { kind: 'tool', tool: 'pilot · read_view', given: 't=all', whole: 'state: t=all\nrows: 5', conversation: null },
      { kind: 'tool', tool: 'Agent', given: 'Count the jars', conversation: 'c2' },
    ]);
  });

  test('tells thinking the file has no text of where the call did nothing else, once', () => {
    expect(putOut(texts({ sent: [thinking(''), thinking('')] }))).toMatchObject([{ kind: 'thinking', text: null }]);
    expect(putOut(texts({ sent: [thinking(''), shown({ kind: 'text', at: at(1), text: 'I look.' })] })).map(({ kind }) => kind)).toEqual(['text']);
    expect(putOut(texts({}))).toEqual([]);
  });
});

describe('What a call did', () => {
  const says = (text: string) => shown({ kind: 'text', at: at(1), text });

  test('is its tools, each with what it was given; else its first words, Markdown’s signs left out; else that it thought; nothing before its texts have come', () => {
    expect(didWords(texts({ sent: [says('I look.'), tool('Read', { file_path: 'recipes/stew.md' }), tool('Bash', { command: 'make test' })] }))).toEqual({ line: 'Read stew.md; Bash make test', title: 'Read stew.md\nBash make test' });
    expect(didWords(texts({ sent: [says(' '), says('## Done\n\n- The **total** is in `snake_case`, a <b>; see [the list](list.md)\n\n```\ncode\n```')] }))?.line).toBe('Done The total is in snake_case, a <b>; see the list');
    expect(didWords(texts({ sent: [shown({ kind: 'thinking', at: at(1), text: '' })] }))?.line).toBe('Thought');
    expect([didWords(undefined), didWords(texts({ held: false }))]).toEqual([null, null]);
    expect(didWords(texts({ sent: [says('word '.repeat(200))] }))!.line.length).toBeLessThanOrEqual(120);
  });

  test('has each of its tools that failed, on the call that asked for it, but one whose use an event says was denied', () => {
    const denied = { key: 'denied:1', kind: 'denied', label: 'Tool use denied', is_error: false, at: at(1), detail: { tool: 'Bash', denial: 'rule', qualifier: null, characters: null, command: null, trigger: null, model: null } };
    const gate = { ...denied, key: 'gate_red:1', kind: 'gate_red', label: 'Gate red', is_error: true, detail: { ...denied.detail, tool: null, denial: null } };
    const one = callOf({ events: [denied, gate] });
    const failing = () => result(4, 'no', { error: true });
    const own = texts({ sent: [tool('Bash', { command: 'a' }, failing()), tool('Bash', { command: 'b' }, failing()), tool('mcp__gitblit__read_file', {}, failing()), tool('Read', {}, result(4, 'yes'))] });
    expect(failedTools(own, one)).toEqual(['Bash', 'gitblit · read_file']);
    expect(failedTools(undefined, one)).toEqual([]);
    expect(signsOf(one, failedTools(own, one)).map(({ kind, words }) => [kind, words])).toEqual([
      ['gate_red', 'Gate red'],
      ['tool_error', 'Tool error ×2'],
      ['denied', 'Tool use denied'],
    ]);
    const columns: CallColumns = { figures: [], shows: [], zone: 'Europe/Amsterdam' };
    expect(wrongsOf(columns, one, false, ['Bash', 'Bash']).map(({ words }) => words)).toEqual(['Gate red', 'Tool error: Bash ×2', 'Tool use denied: Bash, rule']);
  });
});
