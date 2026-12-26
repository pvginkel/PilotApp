/**
 * The reader's rules (F165.2 to F165.4): which state reads a conversation, and the moves that open it at a
 * call; where the days and the long waits stand between the calls; a call's bar, its *Took* and its
 * *Waited* two intervals that never overlap, and what went wrong in it; the conversation's facts, and the
 * words for one the reader stops short in, one that is gone, one refused, and one whose texts come as they
 * open (F154.7). Which items a press reads is items.test.ts's, the colour an event is told in
 * events-tone.test.ts's, and the room a row by Call keeps for the transcript's sign
 * rows-transcript.test.ts's.
 */

import { describe, expect, test } from 'vitest';
import { itemLeft } from '@/lib/dashboard/items';
import { barOf, cutWords, factsOf, lengthWords, placed, readIn, reading, readingFrom, signsOf, stopWords, unreadWords, wrongsOf, type Call, type CallColumns, type Calls, type Reading } from '@/lib/dashboard/reader';
import { drawerNamed } from '@/lib/dashboard/scope';
import { readState, writeState } from '@/lib/dashboard/state';
import { callOf } from '@/testing/reader';

const NO_DETAIL = { qualifier: null, tool: null, characters: null, denial: null, command: null, trigger: null, model: null };

const event = (kind: string, label: string, more: Partial<Call['events'][number]> = {}): Call['events'][number] => ({ key: `${kind}:1`, kind, label, is_error: false, at: '2026-11-12T08:31:07Z', detail: NO_DETAIL, ...more });

/** The figures and the dimensions of the calls' answer, those the reader reads among others. */
const COLUMNS: CallColumns = {
  zone: 'Europe/Amsterdam',
  figures: [
    { key: 'cost', label: 'Cost', format: 'usd', kinds: null },
    { key: 'tokens', label: 'Tokens', format: 'tokens', kinds: ['input', 'cache_write', 'cache_read', 'output'] },
    { key: 'ctx', label: 'Peak context', format: 'tokens', kinds: null },
    { key: 'waited', label: 'Waited', format: 'seconds', kinds: null },
    { key: 'took', label: 'Took', format: 'seconds', kinds: null },
    { key: 'miss_cost', label: 'Miss cost', format: 'usd', kinds: null },
  ],
  shows: [
    { key: 'model', label: 'Model', group: 'attribute' },
    { key: 'effort', label: 'Effort', group: 'attribute' },
    { key: 'miss_cause', label: 'Miss cause', group: 'attribute' },
  ],
};

interface Said {
  waited?: number | null;
  took?: number | null;
  missCost?: number;
  missCause?: string;
  model?: string;
  effort?: string | null;
  events?: Call['events'];
}

/** The call `id` at `first`. */
const call = (id: number, first: string, { waited = null, took = 12, missCost, missCause, model = 'claude-opus-4-5', effort = 'high', events = [] }: Said = {}): Call =>
  callOf({
    key: id,
    call: id,
    label: `Call ${id}`,
    first,
    values: [0.5, 22_200, 21_920, waited, took, missCost ?? null],
    kinds: [null, [1_320, 20_600, 0, 280], null, null, null, null],
    shown: [
      { key: model, label: model },
      { key: effort, label: null },
      { key: missCause ?? null, label: missCause === undefined ? '(No cause)' : null },
    ],
    events,
  });

const conversation = (calls: Call[], total = calls.length): Calls => ({ ...COLUMNS, address: '', look: [], notes: [], conversation: 'c1', window: null, calls, total });

/** The conversation's reading, served whole. */
const readingOf = (more: Partial<Reading>): Reading => ({
  address: '',
  look: [],
  notes: [],
  conversation: 'c1',
  label: 'Sort the spices',
  started_by: null,
  status: 'served',
  why: null,
  stopped: false,
  whole: true,
  characters: 0,
  batch: null,
  batches: [],
  held: 0,
  total: 0,
  calls: [],
  ...more,
});

const NOW = new Date('2026-12-01T12:00:00Z');

describe('A state', () => {
  const view = 't=all&by=project&m=cost.sum&col=none';

  test('reads the conversation opened in the open drawer, and names nothing to look up; any other item, and one of no conversation, is listed', () => {
    const read = (parts: string) => readIn(readState(`${view}${parts}`));
    expect(read('&d=items&it=conversation,c1&call=7')).toBe('c1');
    expect(read('&d=items&sel=p1&it=conversation,c1')).toBe('c1');
    expect([read('&it=conversation,c1'), read('&d=items'), read('&d=items&it=conversation,~'), read('&d=items&it=pturn,36')]).toEqual([null, null, null, null]);
    expect(drawerNamed(readState(`${view}&d=items&sel=p1&it=conversation,c1&call=7`))).toEqual([]);
    expect(drawerNamed(readState(`${view}&d=items&sel=p1&it=conversation,~`))).toHaveLength(2);
  });

  test('moves to a conversation at a call or at none, the list behind it kept for the way back; from a row of the chart the list is that row’s', () => {
    const listing = readState(`${view}&d=items&sel=p1&ig=call`);
    expect(writeState(reading(listing, 'c1', 7))).toBe(`${view}&d=items&sel=p1&ig=call&it=conversation,c1&call=7`);
    expect(writeState(reading(readState(`${view}&call=9`), 'c1', null))).toBe(`${view}&d=items&it=conversation,c1`);
    expect(writeState(itemLeft(reading(listing, 'c1', 7)))).toBe(writeState(listing));
    // As the data tools' `drill` of a Call's row has it (`backend/app/dashboard/drill.py`, `read_in`).
    expect(writeState(readingFrom(readState(`${view.replace('project', 'call')}&d=items&sel=3&ig=event`), '7', 'c1', 7))).toBe(`${view.replace('project', 'call')}&d=items&sel=7&it=conversation,c1&call=7`);
  });
});

describe('The calls', () => {
  test('stand under their day in the engine’s zone, its first alone saying it, each long wait before the call that ended it, over midnight too; a minute said again is told apart', () => {
    const days = placed(
      conversation([
        call(1, '2026-11-12T22:40:05Z'),
        call(2, '2026-11-12T22:40:41Z', { waited: 299 }),
        call(3, '2026-11-12T22:55:00Z', { waited: 300 }),
        call(4, '2026-11-13T07:12:00Z', { waited: 29_700 }),
        call(5, '2026-11-13T07:12:30Z', { waited: 4 }),
      ]),
      NOW,
    ).map(({ day, wait, time, same }) => [day, wait, time, same]);
    expect(days).toEqual([
      ['Thu 12 Nov', null, '23:40', false],
      [null, null, '23:40', true],
      [null, '5 min', '23:55', false],
      ['Fri 13 Nov', '8 h 15 min', '08:12', false],
      [null, null, '08:12', true],
    ]);
  });

  test('say of a wait past the cache’s lifetime so on its line, and on the call’s own bar where the wait has none', () => {
    const past = [event('past_ttl', 'Wait past the cache’s lifetime'), event('cache_miss', 'Cache miss')];
    const calls = conversation([call(1, '2026-11-12T08:00:00Z', { waited: 3_800, missCost: 0.24, missCause: 'ttl', events: past }), call(2, '2026-11-12T08:01:00Z', { waited: 20, events: past.slice(0, 1) })]);
    const [long, short] = placed(calls, NOW);
    expect([long.past, short.past]).toEqual([true, false]);
    expect(wrongsOf(calls, long.call, long.past, []).map(({ words }) => words)).toEqual(['Cache miss: $0.24, ttl']);
    expect(wrongsOf(calls, short.call, short.past, []).map(({ words }) => words)).toEqual(['Wait past the cache’s lifetime']);
    expect(signsOf(long.call, []).map(({ kind }) => kind)).toEqual(['past_ttl', 'cache_miss']);
  });

  test('have a wait’s and a conversation’s length in words', () => {
    expect([40, 720, 3_600, 7_800, 40_000, 86_400 * 3].map(lengthWords)).toEqual(['40 s', '12 min', '1 h', '2 h 10 min', '11 h', '3 days']);
  });
});

describe('A call’s bar', () => {
  test('has its time to the second, its model without the name they all have and its effort, and its figures, a short time to a tenth; the first waited for none, and one with no sending time took none', () => {
    const { time, exact, model, figures } = barOf(COLUMNS, call(4, '2026-11-12T08:31:07Z', { waited: 4.25, took: 71 }));
    expect([time, model]).toEqual(['09:31:07', 'opus-4-5 high']);
    expect(exact).toMatch(/^12 Nov( 2026)? 09:31:07$/);
    expect(figures.map(({ name, words }) => `${name} ${words}`)).toEqual(['Cost $0.50', 'Took 1m 11s', 'Waited 4.3s', 'Context 22k', 'Output 280']);
    const names = (one: Call) => barOf(COLUMNS, one).figures.map(({ name }) => name);
    expect(names(call(1, '2026-11-12T08:31:07Z', { took: null }))).toEqual(['Cost', 'Context', 'Output']);
    expect(barOf(COLUMNS, call(1, '2026-11-12T08:31:07Z', { effort: null })).model).toBe('opus-4-5');
  });

  test('tells its two times apart: Took from the call’s sending to its completion, Waited from the completion of the one before it to its sending', () => {
    const { figures } = barOf(COLUMNS, call(4, '2026-11-12T08:31:07Z', { waited: 4 }));
    expect(figures.filter(({ name }) => ['Took', 'Waited'].includes(name)).map(({ title }) => title)).toEqual(['From the call’s sending to its completion', 'From the completion of the call before it to its own sending']);
  });

  test('says under them what went wrong, the errors first, each with its detail, those that read alike once with their count; the rail’s line has each kind once', () => {
    const denied = (tool: string) => event('denied', 'Tool use denied', { detail: { ...NO_DETAIL, tool, denial: 'rule' } });
    const held = call(4, '2026-11-12T08:31:07Z', {
      events: [
        event('compaction', 'Compaction', { detail: { ...NO_DETAIL, trigger: 'auto' } }),
        denied('Bash'),
        denied('Read'),
        denied('Bash'),
        event('output_saved', 'Output saved to disk', { detail: { ...NO_DETAIL, tool: 'Bash', characters: 90_000 } }),
        event('api_error', 'API error', { is_error: true, detail: { ...NO_DETAIL, qualifier: '529' } }),
        event('gate_red', 'Gate red', { is_error: true }),
      ],
    });
    expect(wrongsOf(COLUMNS, held, false, []).map(({ words }) => words)).toEqual([
      'API error: 529',
      'Gate red',
      'Compaction: auto',
      'Tool use denied: Bash, rule ×2',
      'Tool use denied: Read, rule',
      'Output saved to disk: Bash, 90k characters',
    ]);
    expect(signsOf(held, []).map(({ kind, words }) => [kind, words])).toEqual([
      ['api_error', 'API error'],
      ['gate_red', 'Gate red'],
      ['compaction', 'Compaction'],
      ['denied', 'Tool use denied ×3'],
      ['output_saved', 'Output saved to disk'],
    ]);
  });
});

describe('The conversation', () => {
  test('has its calls, their cost, when it ran and for how long, and its model, or how many where they are more than two', () => {
    const [first, last] = [call(1, '2026-11-12T08:31:07Z'), call(2, '2026-11-12T09:41:07Z')];
    expect(factsOf(conversation([first, last]), NOW)).toEqual(['2 calls', '$1.00', 'Thu 12 Nov 09:31 → 10:41', '1 h 10 min', 'opus-4-5 high']);
    expect(factsOf(conversation([first]), NOW).slice(0, 4)).toEqual(['1 call', '$0.50', 'Thu 12 Nov 09:31 → 09:31', '0 s']);
    const [haiku, sonnet] = ['claude-haiku-4-5', 'claude-sonnet-4-5'].map((model) => call(3, '2026-11-13T09:41:07Z', { model, effort: null }));
    expect(factsOf(conversation([first, haiku]), NOW).slice(2)).toEqual(['Thu 12 Nov 09:31 → Fri 13 Nov 10:41', '25 h', 'opus-4-5 high, haiku-4-5']);
    expect(factsOf(conversation([first, haiku, sonnet]), NOW).at(-1)).toBe('3 models');
    expect(factsOf(conversation([]))).toEqual(['No calls']);
  });

  test('says that the reader stops short of its end, and that its cost is of the calls it holds', () => {
    const cut = conversation([call(1, '2026-11-12T08:31:07Z'), call(2, '2026-11-12T09:41:07Z')], 2_345);
    expect(factsOf(cut, NOW).slice(0, 2)).toEqual(['2,345 calls', '$1.00 in the first 2']);
    expect(stopWords(cut)).toBe('Only the first 2 of its 2,345 calls are shown');
    expect(stopWords(conversation([call(1, '2026-11-12T08:31:07Z')]))).toBeNull();
  });

  test('says in words that its transcript is gone, and why the collector refused it; nothing where it was served', () => {
    const read = (status: Reading['status'], why: string | null = null) => unreadWords(readingOf({ status, why }));
    expect(read('gone')).toBe('The transcript is gone from the collector’s home, so its texts cannot be read. The calls and their figures are Pilot’s record.');
    expect(read('refused', 'the collector answered 500')).toBe('The texts cannot be read: the collector answered 500.');
    expect(read('served')).toBeNull();
  });
});

test('A conversation of more text than comes at once says so and how much there is; any other says nothing', () => {
  const reading = (all: boolean | null, characters: number | null) => readingOf({ whole: all, characters });
  expect(cutWords(reading(false, 2_345_678))).toBe('It holds 2.3 million characters: a long block loads the rest of its text as it opens');
  expect([cutWords(reading(true, 1_999_999)), cutWords(reading(null, null))]).toEqual([null, null]);
});
