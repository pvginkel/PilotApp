/**
 * The items' list (F165.1): its columns, the answer's figures and what is shown with an item that is one
 * row of the record, a call's conversation before them and its tokens by their kinds; what an item has
 * none of left blank; its name and its time; the order it stands in, the answer's until a heading sorts
 * it, the lists of calls apart from the others; how many items it says there are; which of its rows list
 * the calls of their item, and which are read and what they read; and the drawer's moves of the state.
 * What the drawer's head names is scope-drawer.test.ts's.
 */

import { describe, expect, test } from 'vitest';
import {
  countWords,
  inOrder,
  itemColumns,
  itemGrains,
  itemLeft,
  itemOpened,
  itemsOf,
  listsCalls,
  nameOf,
  nameWords,
  readsOf,
  sortOf,
  sortPressed,
  timeOf,
  timeWords,
  UNSORTED,
  type Item,
  type Items,
} from '@/lib/dashboard/items';
import type { Catalogue } from '@/lib/dashboard/queries';
import { readState, writeState } from '@/lib/dashboard/state';

type Shown = Item['shown'][number];
type Figure = Items['figures'][number];

const item = (key: Item['key'], more: Partial<Item> = {}): Item => ({
  key,
  label: null,
  first: '2026-11-12T08:31:07Z',
  last: null,
  values: [],
  kinds: [],
  shown: [],
  focus: false,
  conversation: null,
  session: null,
  turn_seq: null,
  call: null,
  detail: null,
  ...more,
});

const COST: Figure = { key: 'cost', label: 'Cost', format: 'usd', kinds: null };
const TOKENS: Figure = { key: 'tokens', label: 'Tokens', format: 'tokens', kinds: ['input', 'cache_write'] };
const CONVERSATION = { key: 'conversation', label: 'Conversation', group: 'part' } as const;
const MODEL = { key: 'model', label: 'Model', group: 'attribute' } as const;
const MISS = { key: 'miss', label: 'Cache miss', group: 'attribute' } as const;

const list = (grain: string, items: Item[], more: Partial<Items> = {}): Items => ({
  address: '',
  look: [],
  notes: [],
  by: { key: 'project', label: 'Project', group: 'part' },
  grain: { key: grain, one: grain, many: `${grain}s`, figures: [], shows: grain === 'call' ? ['conversation', 'model', 'miss'] : grain === 'event' ? ['event_kind'] : [] },
  figures: [COST, TOKENS],
  shows: [],
  items,
  opened: null,
  selected: null,
  total: items.length,
  window: null,
  zone: 'Europe/Amsterdam',
  ...more,
});

/** What the list says under each heading, by the heading, of each item. */
const said = (items: Items) => itemColumns(items).map(({ label, words }) => [label, ...items.items.map(words)]);

const SPICES: Shown = { key: 'c1', label: 'Sort the spices' };
const CHAT: Shown = { key: 'c2', label: 'Project chat' };
const OPUS: Shown = { key: 'opus', label: 'claude-opus' };

describe('The columns', () => {
  test('of a list of calls are the conversation, the figures with the tokens by their kinds, then the attributes; a flag it does not have and what has no value are blank', () => {
    const calls = list(
      'call',
      [
        item(1, { values: [1.5, 3000], kinds: [null, [1000, 2000]], shown: [SPICES, OPUS, { key: 1, label: 'Cache miss' }] }),
        item(2, { values: [null, 40], kinds: [null, [40, 0]], shown: [CHAT, { key: null, label: '(No model)' }, { key: 0, label: 'No miss' }] }),
      ],
      { shows: [CONVERSATION, MODEL, MISS] },
    );
    expect(said(calls)).toEqual([
      ['Conversation', 'Sort the spices', 'Project chat'],
      ['Cost', '$1.50', '–'],
      ['Tokens', '3.0k', '40'],
      ['Input', '1.0k', '40'],
      ['Cache write', '2.0k', '0'],
      ['Model', 'claude-opus', ''],
      ['Cache miss', 'Cache miss', ''],
    ]);
    expect(itemColumns(calls).map(({ kind }) => kind)).toEqual(['part', 'figure', 'figure', 'figure', 'figure', 'attribute', 'attribute']);
  });

  test('of any other list are its figures alone, the tokens whole; a value with no label of its own reads as it is', () => {
    const sessions = list('session', [item('s1', { values: [2, 3000], kinds: [null, [1000, 2000]] })]);
    expect(said(sessions)).toEqual([
      ['Cost', '$2.00'],
      ['Tokens', '3.0k'],
    ]);
    const events = list('event', [item('denied:4', { shown: [{ key: 'high', label: null }] })], { figures: [], shows: [{ key: 'effort', label: 'Effort', group: 'attribute' }] });
    expect(said(events)).toEqual([['Effort', 'high']]);
  });
});

describe('An item’s name', () => {
  test('is the server’s, else its key; an event and a sitting are named by their time alone', () => {
    const detail = { characters: null, command: null, denial: null, model: null, qualifier: null, tool: null, trigger: null };
    expect(nameOf(item(12, { label: 'Call 12' }))).toBe('Call 12');
    expect(nameOf(item(null, { label: '(No transcript)' }))).toBe('(No transcript)');
    expect(nameOf(item('opus'))).toBe('opus');
    expect(nameOf(item('api_error:5', { detail }))).toBeNull();
    expect(nameOf(item('2026-11-12T08:31:07+00:00'))).toBeNull();
  });

  test('has its time in the engine’s zone, to the second where the item is one row, a heading saying what it is', () => {
    const calls = list('call', [item(1), item(2, { first: null })]);
    const sessions = list('session', [item('s1')]);
    const year = new Date().getFullYear() === 2026 ? '' : ' 2026';
    expect(calls.items.map((each) => timeOf(calls, each))).toEqual([`12 Nov${year} 09:31:07`, null]);
    expect(timeOf(sessions, sessions.items[0])).toBe(`12 Nov${year} 09:31`);
    expect([nameWords(calls), timeWords(calls), nameWords(sessions), timeWords(sessions)]).toEqual(['Call', 'Time', 'Session', 'First call']);
  });
});

describe('The order', () => {
  const sessions = list('session', [
    item('a', { label: 'Turn 10', first: '2026-11-12T08:00:00Z', values: [1, 5] }),
    item('b', { label: 'Turn 2', first: '2026-11-12T09:00:00Z', values: [null, 5] }),
    item('c', { label: 'Turn 1', first: '2026-11-12T10:00:00Z', values: [3, 9] }),
    item('d', { label: 'Turn 3', first: null, values: [2, 5] }),
  ]);
  const order = (column: string, direction: 'asc' | 'desc') => inOrder(sessions, { column, direction }).map((at) => String(sessions.items[at].key)).join('');

  test('is the answer’s until a heading sorts it, by a figure, a name with the numbers in it, or the time; what has nothing there stands last whichever way, and those alike as the answer has them', () => {
    expect(sortOf(sessions, UNSORTED)).toEqual({ column: 'time', direction: 'asc' });
    expect(order('time', 'asc')).toBe('abcd');
    expect(order('time', 'desc')).toBe('cbad');
    expect(order('cost', 'desc')).toBe('cdab');
    expect(order('cost', 'asc')).toBe('adcb');
    expect(order('tokens', 'desc')).toBe('cabd');
    expect(order('name', 'asc')).toBe('cbda');
  });

  test('is turned by a second press on a heading, largest first at the first; one held for the calls, another for every other list, and none for a list without the column', () => {
    const calls = list('call', [item(1, { shown: [SPICES] })], { shows: [CONVERSATION] });
    const projects = list('project', [item('p')], { figures: [TOKENS] });
    const once = sortPressed(sessions, UNSORTED, 'cost');
    expect(once).toEqual({ calls: null, others: { column: 'cost', direction: 'desc' } });
    const twice = sortPressed(sessions, once, 'cost');
    expect(sortOf(sessions, twice)).toEqual({ column: 'cost', direction: 'asc' });
    expect(sortOf(calls, twice)).toEqual({ column: 'time', direction: 'asc' });
    expect(sortOf(projects, twice)).toEqual({ column: 'time', direction: 'asc' });
    const both = sortPressed(calls, twice, 'conversation');
    expect(sortOf(calls, both)).toEqual({ column: 'conversation', direction: 'desc' });
    expect(sortOf(sessions, both)).toEqual({ column: 'cost', direction: 'asc' });
    // The time stands ascending at first, so that its heading turns it.
    expect(sortPressed(sessions, UNSORTED, 'time').others).toEqual({ column: 'time', direction: 'desc' });
  });
});

test('How many items there are is said, the first of them where the list holds no more, and in how many conversations a whole list of calls lies', () => {
  const calls = (...shown: Shown[]) => list('call', shown.map((each, at) => item(at, { shown: [each] })), { shows: [CONVERSATION] });
  expect(countWords(list('session', [item('s1')]))).toBe('1 session');
  expect(countWords(list('session', []))).toBe('0 sessions');
  expect(countWords(calls(SPICES, CHAT, SPICES))).toBe('3 calls in 2 conversations');
  // A stand-in's call lies in none.
  expect(countWords(calls(SPICES, { key: null, label: '(No transcript)' }))).toBe('2 calls');
  expect(countWords({ ...calls(SPICES, CHAT), total: 8250 })).toBe('The first 2 of 8,250 calls, in time order');
});

test('An item’s row lists its calls, but a call’s and a conversation’s; the row of no conversation lists those that have none', () => {
  const lists = (grain: string, key: Item['key']) => listsCalls(list(grain, []), item(key));
  for (const grain of ['project', 'psession', 'event', 'errand']) expect(lists(grain, 'k')).toBe(true);
  expect(lists('project', null)).toBe(true);
  expect([lists('call', 1), lists('call', null), lists('conversation', 'c1'), lists('conversation', null)]).toEqual([false, false, false, true]);
});

test('A press on a conversation’s row reads it, on a call’s its conversation at the call, named where the list says it; the row of no conversation, a stand-in’s call and any other item read none', () => {
  const reads = (grain: string, one: Item, shows: Items['shows'] = []) => readsOf(list(grain, [one], { shows }), one);
  expect(reads('conversation', item('c1', { label: 'Sort the spices' }))).toEqual({ conversation: 'c1', call: null, name: 'Sort the spices' });
  expect(reads('conversation', item(null, { label: '(No transcript)' }))).toBeNull();
  expect(reads('call', item(7, { call: 7, conversation: 'c1' }))).toEqual({ conversation: 'c1', call: 7, name: null });
  expect(reads('call', item(7, { call: 7, conversation: 'c1', shown: [{ key: 'opus', label: 'opus' }, { key: 'c1', label: 'Project chat' }] }), [MODEL, CONVERSATION])).toEqual({ conversation: 'c1', call: 7, name: 'Project chat' });
  expect(reads('call', item(null, { label: '(Estimate: no transcript)' }))).toBeNull();
  expect(reads('event', item('api_error:5', { call: 7, conversation: 'c1' }))).toBeNull();
  expect(reads('pturn', item(36))).toBeNull();
});

test('The grains a list can be of are the catalogue’s, each by its noun of several', () => {
  const measures: Catalogue = {
    part: 'measures',
    grains: [
      { key: 'psession', one: 'Pilot session', many: 'Pilot sessions', figures: [], shows: [] },
      { key: 'call', one: 'call', many: 'calls', figures: [], shows: [] },
    ],
  };
  expect(itemGrains(measures)).toEqual([
    { key: 'psession', label: 'Pilot sessions' },
    { key: 'call', label: 'Calls' },
  ]);
  expect(itemGrains(undefined)).toEqual([]);
});

describe('The drawer’s moves', () => {
  const view = 't=all&by=project&m=cost.sum&col=none';

  test('open it on a row, on the row of none and on all, letting the item and its call go and keeping the grain; an item opened lists its calls, and the way back lets it go', () => {
    const reading = readState(`${view}&d=items&sel=p1&ig=pturn&it=conversation,c1&call=3`);
    const moved = (next: ReturnType<typeof readState>) => writeState(next);
    expect(moved(itemsOf(reading, { value: 'p2' }))).toBe(`${view}&d=items&sel=p2&ig=pturn`);
    expect(moved(itemsOf(reading, { value: null }))).toBe(`${view}&d=items&sel=~&ig=pturn`);
    expect(moved(itemsOf(reading, null))).toBe(`${view}&d=items&ig=pturn`);
    expect(moved(itemOpened(reading, 'pturn', '36'))).toBe(`${view}&d=items&sel=p1&ig=pturn&it=pturn,36`);
    expect(moved(itemOpened(reading, 'project', null))).toBe(`${view}&d=items&sel=p1&ig=pturn&it=project,~`);
    expect(moved(itemLeft(reading))).toBe(`${view}&d=items&sel=p1&ig=pturn`);
  });
});
