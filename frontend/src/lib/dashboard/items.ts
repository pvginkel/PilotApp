/**
 * The items behind a row, or behind all of a view, as the drawer lists them (F165.1; the mockup's
 * `drawer.js`): a table at a grain, its columns the answer's own. With an item that is one row of the
 * record come the parts it lies in, a call's conversation, and last its attributes; between them the
 * figures an item carries, such a row's tokens by their kinds after them. An item's name is the server's,
 * its time under it, to the second where it is one row. A word an item has none of is left blank, a flag it
 * does not have among them.
 *
 * The list stands in the answer's order, the earliest first, until a heading sorts it, by its name, its
 * time or a column: a sort of the page's alone, over the items the list holds, one for the lists of calls
 * and one for every other. One that has no such column stands in the answer's order. An item with nothing
 * in the column stands last whichever way.
 *
 * A press on an item lists its calls, and one on a conversation or on a call reads the conversation, at that
 * call (`reader.ts`); the row of no conversation lists the calls that lie in none, and one that stands in for
 * a Turn's calls leads nowhere.
 *
 * And the drawer's moves of the state: the items of a row or of all, an item opened, which lists its
 * calls, and the way back to the list. Pure, with no DOM.
 */

import type { components } from '@/lib/api/generated/types';
import { dayTime, dayTimeSeconds } from './dates';
import { tokenKindWords } from './describe';
import { figure, whole } from './figures';
import type { Catalogue } from './queries';
import { sortedBy, type Sort } from './sorts';
import { NO_ITEM, type ViewState } from './state';

export type Items = components['schemas']['ItemsResponseSchema.ac264a0'];
export type Item = Items['items'][number];

/** The grain of a conversation's calls and of an opened item's, and that of the conversations. */
const CALL = 'call';
const CONVERSATION = 'conversation';

/** The sorts by an item's name and by its time, which stand in one column of the list. */
export const NAME = 'name';
export const TIME = 'time';

const IN_TIME: Sort = { column: TIME, direction: 'asc' };

/** The sorts the page holds: of the lists of calls, and of the others; none, the answer's order. */
export interface ItemSorts {
  calls: Sort | null;
  others: Sort | null;
}

export const UNSORTED: ItemSorts = { calls: null, others: null };

interface ItemColumn {
  key: string;
  label: string;
  kind: 'figure' | 'part' | 'attribute';
  /** What an item is sorted by in it; none where it has nothing there. */
  value: (item: Item) => number | string | null;
  words: (item: Item) => string;
}

const capital = (words: string) => `${words.charAt(0).toUpperCase()}${words.slice(1)}`;

/** Whether an item of the list is one row of the record, a call or an event, and no part that holds some. */
const oneRow = (items: Items): boolean => items.grain.shows.length > 0;

/** The columns after an item's name: the parts it lies in, the answer's figures, a row's tokens split by their kinds, then its attributes. */
export function itemColumns(items: Items): ItemColumn[] {
  const shown = items.shows.map(({ key, label, group }, at): ItemColumn => {
    const value = ({ shown }: Item) => (shown[at].key === null || shown[at].key === 0 ? null : (shown[at].label ?? String(shown[at].key)));
    return { key, label, kind: group === 'part' ? 'part' : 'attribute', value, words: (item) => value(item) ?? '' };
  });
  const figures: ItemColumn[] = [];
  items.figures.forEach(({ key, label, format, kinds }, at) => {
    figures.push({ key, label, kind: 'figure', value: (item) => item.values[at], words: (item) => figure(format, item.values[at]) });
    if (kinds === null || !oneRow(items)) return;
    kinds.forEach((kind, part) => {
      const value = (item: Item) => item.kinds[at]?.[part] ?? null;
      figures.push({ key: `${key}.${kind}`, label: tokenKindWords(kind), kind: 'figure', value, words: (item) => figure(format, value(item)) });
    });
  });
  return [...shown.filter(({ kind }) => kind === 'part'), ...figures, ...shown.filter(({ kind }) => kind === 'attribute')];
}

/** The headings of the names' column: what an item is, and what its time is. */
export const nameWords = ({ grain }: Items): string => capital(grain.one);
export const timeWords = (items: Items): string => (oneRow(items) ? 'Time' : 'First call');

/** An item's name; none for one its time alone names, as an event, and a sitting, whose key it is. */
export const nameOf = ({ label, key, first, detail }: Item): string | null =>
  label ?? (first !== null && (detail !== null || (typeof key === 'string' && Date.parse(key) === Date.parse(first))) ? null : String(key));

/** An item's time, in the engine's zone; none where it has none. */
export function timeOf(items: Items, { first }: Item): string | null {
  if (first === null) return null;
  return oneRow(items) ? dayTimeSeconds(first, items.zone) : dayTime(first, items.zone);
}

const kindOf = ({ grain }: Items): keyof ItemSorts => (grain.key === CALL ? 'calls' : 'others');

/** The sort `items` stands in: the page's for a list of its kind, where it has the column, else by time. */
export function sortOf(items: Items, sorts: ItemSorts): Sort {
  const held = sorts[kindOf(items)];
  return held !== null && [NAME, TIME, ...itemColumns(items).map(({ key }) => key)].includes(held.column) ? held : IN_TIME;
}

/** The page's sorts after a press on `items`' heading `column`: descending first, then the other way. */
export const sortPressed = (items: Items, sorts: ItemSorts, column: string): ItemSorts => ({ ...sorts, [kindOf(items)]: sortedBy(sortOf(items, sorts), column) });

/** The items' places in the answer, in the order of `sort`: those that are alike there in the answer's. */
export function inOrder(items: Items, { column, direction }: Sort): number[] {
  const value: ItemColumn['value'] =
    column === NAME ? nameOf : column === TIME ? ({ first }) => (first === null ? null : Date.parse(first)) : itemColumns(items).find(({ key }) => key === column)!.value;
  const values = items.items.map(value);
  const way = direction === 'asc' ? 1 : -1;
  return values
    .map((_, at) => at)
    .sort((a, b) => {
      const [one, other] = [values[a], values[b]];
      if (one === null || other === null) return Number(one === null) - Number(other === null);
      return way * (typeof one === 'string' ? one.localeCompare(String(other), 'en', { numeric: true }) : one - Number(other));
    });
}

/** How many items there are, and that the list holds the first of them where it holds no more; and a whole list of calls that lie in several conversations, in how many. */
export function countWords({ grain, items, total, shows }: Items): string {
  if (items.length < total) return `The first ${whole(items.length)} of ${whole(total)} ${grain.many}, in time order`;
  const at = shows.findIndex(({ key }) => key === CONVERSATION);
  const lie = new Set(items.flatMap(({ shown }) => (at < 0 || shown[at].key === null ? [] : [shown[at].key]))).size;
  return `${whole(total)} ${total === 1 ? grain.one : grain.many}${lie > 1 ? ` in ${whole(lie)} conversations` : ''}`;
}

/** The grains a list can be of, each with the noun of several. */
export const itemGrains = (measures: Catalogue | undefined): { key: string; label: string }[] => (measures?.grains ?? []).map(({ key, many }) => ({ key, label: capital(many) }));

/** The noun of the opened item's grain, as the head writes it. */
export const grainWords = (measures: Catalogue | undefined, grain: string): string => capital(measures?.grains?.find(({ key }) => key === grain)?.one ?? grain);

/** What a press on an item's row reads: a conversation, at a call where it is a call's, with its name where the list says it; none for a row that reads none. */
export function readsOf({ grain, shows }: Items, item: Item): { conversation: string; call: number | null; name: string | null } | null {
  if (grain.key === CONVERSATION) return item.key === null ? null : { conversation: String(item.key), call: null, name: nameOf(item) };
  if (grain.key !== CALL || item.conversation === null || item.call === null) return null;
  const at = shows.findIndex(({ key }) => key === CONVERSATION);
  return { conversation: item.conversation, call: item.call, name: at < 0 ? null : item.shown[at].label };
}

/** Whether a press on an item's row lists its calls: not a call's, which holds none, nor a conversation's, which is read. */
export const listsCalls = ({ grain }: Items, { key }: Item): boolean => grain.key !== CALL && (grain.key !== CONVERSATION || key === null);

/** An item's key as a state writes it, decoded. */
export const itemKey = ({ key }: Item): string | null => (key === null ? null : String(key));

/** The drawer open on the items of the By's row `selected`, or of all with none. */
export const itemsOf = (state: ViewState, selected: ViewState['selected']): ViewState => ({ ...state, ...NO_ITEM, drawer: true, selected });

/** The drawer on the calls of the item `key` of `grain`. */
export const itemOpened = (state: ViewState, grain: string, key: string | null): ViewState => ({ ...state, item: { grain, key }, call: null });

/** The drawer back on the list the item was opened from. */
export const itemLeft = (state: ViewState): ViewState => ({ ...state, item: null, call: null });
