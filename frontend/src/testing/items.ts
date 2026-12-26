/** The items of the drawer's list as the API gives them, invented: an item, and a list of a grain's, with two figures and what a list of calls shows with each. */

import type { Item, Items } from '@/lib/dashboard/items';

type Figure = Items['figures'][number];

/** An item of the key `key`, with no name, no figure and nothing shown with it. */
export const item = (key: Item['key'], more: Partial<Item> = {}): Item => ({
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
export const TOKENS: Figure = { key: 'tokens', label: 'Tokens', format: 'tokens', kinds: ['input', 'cache_write'] };
export const CONVERSATION = { key: 'conversation', label: 'Conversation', group: 'part' } as const;
export const MODEL = { key: 'model', label: 'Model', group: 'attribute' } as const;
export const MISS = { key: 'miss', label: 'Cache miss', group: 'attribute' } as const;

/** A project's items at the grain `grain`, their figures the cost and the tokens. */
export const list = (grain: string, items: Item[], more: Partial<Items> = {}): Items => ({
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
