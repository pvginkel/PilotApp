/**
 * The reader's rules (F165.2 to F165.4), held with no page, the modules being pure: which state reads a
 * conversation, and the moves that open it at a call; which items a press reads and which it does not;
 * where the days and the long waits stand between the calls; a call's bar, its *Took* and its *Waited* two
 * intervals that never overlap, and what went wrong in it; the conversation's facts, and the words for one
 * the reader stops short in, one that is gone and one refused; and the room a row by Call keeps for the
 * transcript's sign. No browser, no backend.
 */

import { expect, test } from '@playwright/test';
import { toneOf } from '@/lib/dashboard/events';
import { itemLeft, readsOf, type Item, type Items } from '@/lib/dashboard/items';
import { barOf, factsOf, lengthWords, placed, readIn, reading, readingFrom, signsOf, stopWords, unreadWords, wrongsOf, type Call, type Calls, type Reading } from '@/lib/dashboard/reader';
import { layOut, type Rows } from '@/lib/dashboard/rows-layout';
import { drawerNamed } from '@/lib/dashboard/scope';
import { readState, writeState } from '@/lib/dashboard/state';

const NO_DETAIL = { qualifier: null, tool: null, characters: null, denial: null, command: null, trigger: null, model: null };

const event = (kind: string, label: string, more: Partial<Call['events'][number]> = {}): Call['events'][number] => ({ key: `${kind}:1`, kind, label, is_error: false, at: '2026-11-12T08:31:07Z', detail: NO_DETAIL, ...more });

/** The figures and the dimensions of the calls' answer, those the reader reads among others. */
const COLUMNS = {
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
} as unknown as Pick<Calls, 'figures' | 'shows' | 'zone'>;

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
const call = (id: number, first: string, { waited = null, took = 12, missCost, missCause, model = 'claude-opus-4-5', effort = 'high', events = [] }: Said = {}) =>
  ({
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
  }) as unknown as Call;

const conversation = (calls: Call[], total = calls.length) => ({ ...COLUMNS, calls, total }) as unknown as Calls;

const NOW = new Date('2026-12-01T12:00:00Z');

test.describe('A state', () => {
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

test('A press on a conversation’s row reads it, on a call’s its conversation at the call, named where the list says it; the row of no conversation, a stand-in’s call and any other item read none', () => {
  const list = (grain: string, shows: string[] = []) => ({ grain: { key: grain }, shows: shows.map((key) => ({ key })) }) as unknown as Items;
  const item = (more: Partial<Item>) => ({ key: null, label: null, first: null, detail: null, conversation: null, call: null, shown: [], ...more }) as Item;
  expect(readsOf(list('conversation'), item({ key: 'c1', label: 'Sort the spices' }))).toEqual({ conversation: 'c1', call: null, name: 'Sort the spices' });
  expect(readsOf(list('conversation'), item({ label: '(No transcript)' }))).toBeNull();
  expect(readsOf(list('call'), item({ key: 7, call: 7, conversation: 'c1' }))).toEqual({ conversation: 'c1', call: 7, name: null });
  expect(readsOf(list('call', ['model', 'conversation']), item({ key: 7, call: 7, conversation: 'c1', shown: [{ key: 'opus', label: 'opus' }, { key: 'c1', label: 'Project chat' }] }))).toEqual({ conversation: 'c1', call: 7, name: 'Project chat' });
  expect(readsOf(list('call'), item({ label: '(Estimate: no transcript)' }))).toBeNull();
  expect(readsOf(list('event'), item({ key: 'api_error:5', call: 7, conversation: 'c1' }))).toBeNull();
  expect(readsOf(list('pturn'), item({ key: 36 }))).toBeNull();
});

test.describe('The calls', () => {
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

test.describe('A call’s bar', () => {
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

  test('tells an error and a cache miss in the danger colour, a tool’s output saved muted, and anything else, the labeller’s kinds among them, in the warning’s', () => {
    expect([toneOf('api_error', true), toneOf('gate_red', true), toneOf('cache_miss', false)]).toEqual(['danger', 'danger', 'danger']);
    expect([toneOf('compaction', false), toneOf('gate_slow', false), toneOf('output_saved', false)]).toEqual(['warning', 'warning', 'quiet']);
  });
});

test.describe('The conversation', () => {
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
    const read = (status: Reading['status'], why: string | null = null) => unreadWords({ status, why } as Reading);
    expect(read('gone')).toBe('The transcript is gone from the collector’s home, so its texts cannot be read. The calls and their figures are Pilot’s record.');
    expect(read('refused', 'the collector answered 500')).toBe('The texts cannot be read: the collector answered 500.');
    expect(read('served')).toBeNull();
  });
});

test('A row by Call keeps room after its label for the transcript’s sign, at rest and under the pointer; the row of the stand-ins has none', () => {
  const measure = (text: string) => text.length * 5;
  const row = (key: number | null, label: string, thread: string | null) => ({ key, label, at: null, focus: false, marked: false, conversation: thread, values: [1], n: [1], split: null, marks: null });
  const rows = {
    address: '',
    zone: 'Europe/Amsterdam',
    by: { key: 'call', label: 'Call' },
    measures: [{ key: 'cost.sum', format: 'usd', aggregate: 'sum', median: null, over: 0 }],
    color: null,
    sort: { direction: 'desc', column: 'cost.sum' },
    all: { values: [3], n: [3], split: null, marks: null },
    rows: [row(7, 'Call 7', 'c1'), row(8, 'Call 8 of a conversation with a name far longer than its room', 'c1'), row(null, '(Estimate: no transcript)', null)],
    total_rows: 3,
  } as unknown as Rows;
  const { rows: lines, itemsX } = layOut(rows, { width: 700, relative: false, all: false, measure, names: ['Cost'], ringOf: () => null });
  const [short, long, none] = lines;
  expect(short.transcript).toMatchObject({ rest: 6 + measure('Call 7') + 4, hover: 6 + measure('Call 7') + 4 });
  expect(long.label).toMatch(/…$/);
  expect(long.hover.length).toBeLessThan(long.label.length);
  expect(long.transcript!.rest).toBe(6 + measure(long.label) + 4);
  expect(long.transcript!.hover + 12).toBeLessThanOrEqual(itemsX - 4);
  expect(none.transcript).toBeNull();
});
