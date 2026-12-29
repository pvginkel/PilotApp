/**
 * The dashboard's reads (F160.6). A view's figures are queries each keyed by the parts of its state it
 * is read of (`state.ts`), so that a change of another part, a look or a row selected, asks nothing,
 * under `FIGURES`, the first part of the key of every query the walk's event makes stale
 * (`use-walk-reads.ts`); each read takes the query's signal, so that one superseded is cancelled.
 * They are kept until the walk's event, never stale by age.
 *
 * The quick filters' counts and amounts are a task's answer over the stream (`task.ts`), read as a
 * figure is: a walk asks them again with the view's rows, and a read superseded or dropped cancels
 * its task. By's counts are a task's too, asked as By's panel opens and followed by the dashboard
 * (`by-counts.ts`), kept with their tab under `FIGURES` by no query's read: a walk leaves them stale
 * and asks nothing.
 *
 * A state from outside the page, a link opened cold, is read through the server's normal form
 * first (`GET /api/projects/ui/dashboard/address`), since the page reads the server's forms alone:
 * the address of a text is the server's at the page's first read of it, and a normal form is its
 * own.
 *
 * What a view may name, the catalogue's parts, and the person's favourites are no figures: the
 * walk's event leaves them. A write of the dashboard's reads again what it changed, and no more; a
 * write through a generated mutation hook reads no figure and no label again (`KEPT_FROM_WRITES`).
 *
 * No route labels a value of a dimension, so a value the page was not told the label of, by a row
 * it drilled from or a pane's values, is looked up among the values of a scope that holds it
 * (`labelQuery`, `valuesNamed` in `scope.ts`): a value has one label in every scope, so the lookup
 * is keyed without the scope it was asked in, and the walk's event leaves it.
 */

import { queryOptions, type QueryClient } from '@tanstack/react-query';
import { toApiError } from '@/lib/api/api-error';
import { api } from '@/lib/api/client';
import { WRITES_PASS_OVER } from '@/lib/api/generated/hooks';
import type { components } from '@/lib/api/generated/types';
import type { Items } from './items';
import { reading, type Calls, type Reading } from './reader';
import type { Place } from './reader-texts';
import type { Rows } from './rows-layout';
import type { Strip } from './series-events';
import type { Series } from './series-layout';
import { entryOn, lookOf, readState, writeState, type ViewState } from './state';
import { taskAnswer, type Listen } from './task';

type Address = components['schemas']['AddressResponseSchema.b67cf98'];
type WholeTexts = components['schemas']['ReadingTextsResponseSchema.ac264a0'];
type WholeBlock = components['schemas']['ReadingBlockResponseSchema.ac264a0'];
export type Values = components['schemas']['ValuesResponseSchema.b67cf98'];
export type Catalogue = components['schemas']['CatalogueResponseSchema.b67cf98'];
export type Favourites = components['schemas']['FavouritesSchema.ddf95d6'];
export type SavedView = components['schemas']['CatalogueResponseSchema.b67cf98.SavedViewSchema'];
export type QuickFilter = components['schemas']['CatalogueResponseSchema.b67cf98.QuickFilterSchema'];
export type CustomRatio = components['schemas']['CatalogueResponseSchema.b67cf98.CustomRatioSchema'];
type CataloguePart = Catalogue['part'];

/** The first part of the key of every query of the record's figures. */
export const FIGURES = 'dashboard';

/** The `meta` flag of a query whose answer comes over the stream: one the stream dropped never lands. */
export const OVER_STREAM = 'overStream';

/**
 * The `meta` of a read the engine answers, a figure's or a label's: a write's read of every query
 * passes over it, the walk's event keeping a figure current (`use-walk-reads.ts`) and a label found
 * kept (`labelQuery`).
 */
export const KEPT_FROM_WRITES = { [WRITES_PASS_OVER]: true };

/** The quick filters' counts and amounts of a view (`backend/app/schemas/dashboard.py`, `QuickFilterCountsSchema`), the task's result. */
export interface QuickFilterCounts {
  quick_filters: { key: string; count: number; amount: number | null }[];
}

const ADDRESS = 'dashboard.address';

const ENTRY = 'dashboard.entry';

const COUNTS = 'quick-filters';

const CATALOGUE = 'dashboard.catalogue';

const FAVOURITES = 'dashboard.favourites';

const LABEL = 'dashboard.label';

const PREFIX = '#dash/';

/** An address's state, its `#dash/` read off. */
export const stateOf = (address: string): string => (address.startsWith(PREFIX) ? address.slice(PREFIX.length) : address);

/** The normal form of `written`, a state as an address carries it; a normal form is its own, once read. */
export function addressQuery(queryClient: QueryClient, written: string) {
  return queryOptions({
    queryKey: [ADDRESS, written],
    queryFn: async ({ signal }): Promise<Address> => {
      const { data, error, response } = await api.GET('/api/projects/ui/dashboard/address', { params: { query: { state: written } }, signal });
      if (error !== undefined) throw toApiError(error, response.status);
      const normal = stateOf(data.address);
      if (normal !== written) queryClient.setQueryData([ADDRESS, normal], data);
      return data;
    },
    staleTime: Infinity,
  });
}

/**
 * The view opened on `focus`, the server's entry on it, none asking nothing: read at each opening, the
 * `press` its number, and kept for none after it, since the weeks it takes and the By it opens are the
 * record's at that time.
 */
export function entryQuery(focus: ViewState['focus'], press: number) {
  const written = focus === null ? '' : entryOn(focus);
  return queryOptions({
    queryKey: [ENTRY, written, press],
    queryFn: async ({ signal }): Promise<Address> => {
      const { data, error, response } = await api.GET('/api/projects/ui/dashboard/address', { params: { query: { state: written } }, signal });
      if (error !== undefined) throw toApiError(error, response.status);
      return data;
    },
    staleTime: Infinity,
    gcTime: 0,
  });
}

/** `address`, a normal form the server wrote, known as its own, so that the page asks nothing of it. */
export function knowNormal(queryClient: QueryClient, address: string): void {
  const normal = stateOf(address);
  queryClient.setQueryData<Address>([ADDRESS, normal], { address, look: lookOf(readState(normal)), notes: [] });
}

/** Every normal form the page holds asked again where it is read, the server's forms having changed under them. */
export function normalFormsChanged(queryClient: QueryClient): Promise<void> {
  return queryClient.invalidateQueries({ queryKey: [ADDRESS] });
}

/** What a view draws: a row per value of its By, or a series in order or over time. */
export type Answer = Rows | Series;

/** An answer's shape: the route that gives it. */
export type Shape = 'rows' | 'series';

async function rowsOf(state: string, signal: AbortSignal): Promise<Rows> {
  const { data, error, response } = await api.GET('/api/projects/ui/dashboard/rows', { params: { query: { state } }, signal });
  if (error !== undefined) throw toApiError(error, response.status);
  return data;
}

async function seriesOf(state: string, signal: AbortSignal): Promise<Series> {
  const { data, error, response } = await api.GET('/api/projects/ui/dashboard/series', { params: { query: { state } }, signal });
  if (error !== undefined) throw toApiError(error, response.status);
  return data;
}

/** A view's answer of the shape it draws, `key` the parts of its state it is read of (`answerKey`): its series, or its rows, never both. */
export function answerQuery(shape: Shape, key: string) {
  return queryOptions({
    queryKey: [FIGURES, shape, key],
    queryFn: ({ signal }): Promise<Answer> => (shape === 'series' ? seriesOf(key, signal) : rowsOf(key, signal)),
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    meta: KEPT_FROM_WRITES,
  });
}

/** The events of a series' points, `key` the parts of its state they are read of (`eventsKey`): a query of their own, which never holds the series up. */
export function eventsQuery(key: string) {
  return queryOptions({
    queryKey: [FIGURES, 'events', key],
    queryFn: async ({ signal }): Promise<Strip> => {
      const { data, error, response } = await api.GET('/api/projects/ui/dashboard/series/events', { params: { query: { state: key } }, signal });
      if (error !== undefined) throw toApiError(error, response.status);
      return data;
    },
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    meta: KEPT_FROM_WRITES,
  });
}

/** The items behind a row of a view, or behind all of it, or an opened item's calls, `key` the parts of its state they are read of (`itemsKey`). */
export function itemsQuery(key: string) {
  return queryOptions({
    queryKey: [FIGURES, 'items', key],
    queryFn: async ({ signal }): Promise<Items> => {
      const { data, error, response } = await api.GET('/api/projects/ui/dashboard/items', { params: { query: { state: key } }, signal });
      if (error !== undefined) throw toApiError(error, response.status);
      return data;
    },
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    meta: KEPT_FROM_WRITES,
  });
}

/** The view a conversation is read in: all of it, over all time and with no chips, whatever view opened it. */
const WHOLE = readState('t=all&by=conversation&m=cost.sum&col=none');

/** Every call of `conversation`, with its events. */
export function callsQuery(conversation: string) {
  return queryOptions({
    queryKey: [FIGURES, 'calls', conversation],
    queryFn: async ({ signal }): Promise<Calls> => {
      const params = { path: { transcript_id: conversation }, query: { state: writeState(WHOLE) } };
      const { data, error, response } = await api.GET('/api/projects/ui/dashboard/conversations/{transcript_id}/calls', { params, signal });
      if (error !== undefined) throw toApiError(error, response.status);
      return data;
    },
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    meta: KEPT_FROM_WRITES,
  });
}

/** A read of a conversation's texts, asked again at every opening of a reader (F154.7), what the page holds of it drawn meanwhile. */
const ASKED_AT_OPENING = { staleTime: Infinity, refetchOnMount: 'always', refetchOnWindowFocus: false, meta: KEPT_FROM_WRITES } as const;

/** What the reader asks of `conversation`'s texts: its head and the batch `batch`, or with none the one that holds `call`. */
async function readingOf(conversation: string, call: number | null, batch: number | null, signal: AbortSignal): Promise<Reading> {
  const query = { state: writeState(reading(WHOLE, conversation, call)), ...(batch === null ? {} : { batch }) };
  const { data, error, response } = await api.GET('/api/projects/ui/dashboard/conversations/{transcript_id}/reading', { params: { path: { transcript_id: conversation }, query }, signal });
  if (error !== undefined) throw toApiError(error, response.status);
  return data;
}

/**
 * The reading of `conversation`, its head and its first batch of texts, the one that holds `call`, the
 * call selected as it is first asked; asked again it is of the batch the page holds of it, so that no
 * text leaves the page.
 */
export function readingQuery(conversation: string, call: number | null) {
  return queryOptions({
    queryKey: [FIGURES, 'reading', conversation],
    queryFn: ({ signal, client, queryKey }): Promise<Reading> => readingOf(conversation, call, client.getQueryData<Reading>(queryKey)?.batch ?? null, signal),
    ...ASKED_AT_OPENING,
  });
}

/** Another batch of the texts of `conversation`, `batch` its place, read as its first is. */
export function batchQuery(conversation: string, batch: number) {
  return queryOptions({
    queryKey: [FIGURES, 'reading', conversation, batch],
    queryFn: ({ signal }): Promise<Reading> => readingOf(conversation, null, batch, signal),
    ...ASKED_AT_OPENING,
  });
}

/** Every block of `conversation` that its batches cut, whole, in the one answer they come in where they add up to little enough (F154.7); read as the batches are. */
export function textsQuery(conversation: string) {
  return queryOptions({
    queryKey: [FIGURES, 'reading', conversation, 'texts'],
    queryFn: async ({ signal }): Promise<WholeTexts> => {
      const params = { path: { transcript_id: conversation }, query: { state: writeState(reading(WHOLE, conversation, null)) } };
      const { data, error, response } = await api.GET('/api/projects/ui/dashboard/conversations/{transcript_id}/reading/texts', { params, signal });
      if (error !== undefined) throw toApiError(error, response.status);
      return data;
    },
    ...ASKED_AT_OPENING,
  });
}

/** The block at `place` of `conversation`, whole, one of more text than comes in one answer; read as the batches are. */
export function blockQuery(conversation: string, { call, part, index }: Place) {
  return queryOptions({
    queryKey: [FIGURES, 'reading', conversation, call, part, index],
    queryFn: async ({ signal }): Promise<WholeBlock> => {
      const params = { path: { transcript_id: conversation }, query: { state: writeState(reading(WHOLE, conversation, null)), call, part, index } };
      const { data, error, response } = await api.GET('/api/projects/ui/dashboard/conversations/{transcript_id}/reading/block', { params, signal });
      if (error !== undefined) throw toApiError(error, response.status);
      return data;
    },
    ...ASKED_AT_OPENING,
  });
}

/** The values of `dimension` in `scope`, a view's (`scopeKey`), less its own chips: those whose label or key holds `search`. */
export function valuesQuery(scope: string, dimension: string, search: string) {
  return queryOptions({
    queryKey: [FIGURES, 'values', scope, dimension, search],
    queryFn: async ({ signal }): Promise<Values> => {
      const query = { state: scope, dimension, ...(search === '' ? {} : { search }) };
      const { data, error, response } = await api.GET('/api/projects/ui/dashboard/values', { params: { query }, signal });
      if (error !== undefined) throw toApiError(error, response.status);
      return data;
    },
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    meta: KEPT_FROM_WRITES,
  });
}

/**
 * The quick filters' counts and amounts in a view's scope, `key` the parts of its state they are read
 * of (`countsKey`), under the quick filters that are on: each one's count of what it keeps and its
 * figure's sum over it. Asked on the stream `stream`, where the page holds one, which the server
 * cancels the task with when it ends. A read cancelled cancels its task once the start has answered,
 * so the start is never cancelled itself: its task's id is always known.
 */
export function quickFilterCountsQuery(key: string, listen: Listen, stream: string | null) {
  return queryOptions({
    queryKey: [FIGURES, COUNTS, key],
    queryFn: ({ signal }) =>
      taskAnswer<QuickFilterCounts>(listen, signal, async () => {
        const { data, error, response } = await api.POST('/api/projects/ui/dashboard/counts/quick-filters', {
          params: { query: { state: key, request_id: stream } },
        });
        if (error !== undefined) throw toApiError(error, response.status);
        return data.task_id;
      }),
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    // A read asked again starts its task again, which holds the engine again: a failure waits for its Retry.
    retry: false,
    meta: { ...KEPT_FROM_WRITES, [OVER_STREAM]: true },
  });
}

/**
 * The figures of every state that names the ratio `key`, as a measure or a threshold's, asked again
 * where they are read: the ratio changed under them.
 */
export function ratioChanged(queryClient: QueryClient, key: string): Promise<void> {
  // A stored ratio's key is lowercase letters, digits and underscores (`backend/app/schemas/dashboard_store.py`, `LOADED_KEY`; `DashboardStoreService._key`).
  const named = new RegExp(`(^|[=,])r:${key}(?=$|&)`);
  return queryClient.invalidateQueries({ queryKey: [FIGURES], predicate: (query) => query.queryKey.some((part) => typeof part === 'string' && named.test(part)) });
}

/** The quick filters' counts asked again in every scope, a quick filter made or removed. */
export function quickFiltersChanged(queryClient: QueryClient): Promise<void> {
  return queryClient.invalidateQueries({ queryKey: [FIGURES, COUNTS] });
}

/** A value's text as a state writes it, decoded; none for the value with none. */
export const valueText = (key: Values['values'][number]['key']): string | null => (key === null ? null : String(key));

/**
 * The label of `dimension`'s value `value`, looked up among its values in `scope`, a state, the
 * value itself where it has no label of its own; none where the scope holds no such value. A label
 * found is kept; a value not found is looked up again where a view next shows it.
 */
export function labelQuery(dimension: string, value: string, scope: string) {
  return queryOptions({
    queryKey: [LABEL, dimension, value],
    queryFn: async ({ signal }): Promise<string | null> => {
      const query = { state: scope, dimension, search: value };
      const { data, error, response } = await api.GET('/api/projects/ui/dashboard/values', { params: { query }, signal });
      if (error !== undefined) throw toApiError(error, response.status);
      const found = data.values.find((each) => valueText(each.key) === value);
      return found === undefined ? null : (found.label ?? value);
    },
    staleTime: (query) => (query.state.data === null ? 0 : Infinity),
    refetchOnWindowFocus: false,
    meta: KEPT_FROM_WRITES,
  });
}

/** The label of `dimension`'s value `value`, which the page was told, none where the value is its own, known so that it is never looked up. */
export function knowLabel(queryClient: QueryClient, dimension: string, value: string, label: string | null): void {
  queryClient.setQueryData(labelQuery(dimension, value, '').queryKey, label ?? value);
}

/** A part of the catalogue: `stored`, what the dashboard stores, is everyone's and changes under the page. */
export function catalogueQuery(part: CataloguePart) {
  return queryOptions({
    queryKey: [CATALOGUE, part],
    queryFn: async ({ signal }): Promise<Catalogue> => {
      const { data, error, response } = await api.GET('/api/projects/ui/dashboard/catalogue', { params: { query: { part } }, signal });
      if (error !== undefined) throw toApiError(error, response.status);
      return data;
    },
    staleTime: Infinity,
  });
}

/** The signed-in person's favourites: the views they starred, in the order starred, and their dimensions. */
export function favouritesQuery() {
  return queryOptions({
    queryKey: [FAVOURITES],
    queryFn: async ({ signal }): Promise<Favourites> => {
      const { data, error, response } = await api.GET('/api/projects/ui/dashboard/favourites', { signal });
      if (error !== undefined) throw toApiError(error, response.status);
      return data;
    },
    staleTime: Infinity,
  });
}
