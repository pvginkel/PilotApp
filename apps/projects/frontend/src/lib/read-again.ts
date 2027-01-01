/**
 * Reads queries of the page's again, never over a read under way: one whose read is under way is read again once that read
 * lands. A read made over one cancels it, so events closer together than a read takes would keep every read from landing, and
 * an `await` on the query's invalidation, as Create project's, from ending. A read under way may predate what it is read again
 * for, and is not taken for it. Several askings of one query in a turn are one.
 *
 * A query no screen shows is not read: it is marked, and read when one shows it again. Until that read lands it is known as
 * changed unshown, since what the cache holds of it may predate what it was to be read again for.
 */

import { hashKey, type Query, type QueryFilters, type QueryKey } from '@tanstack/react-query';
import { queryClient } from '@/lib/query-client';

const cache = queryClient.getQueryCache();
/** The queries to be read again as the turn ends. */
const due = new Set<Query>();
/** Those to be read again once the read under way lands. */
const owed = new Set<Query>();
/** Those that were to be read again while no screen showed them, by their hash, each until a read of it lands. */
const unshown = new Set<string>();

/** Whether the query was to be read again while no screen showed it, and no read of it has landed since. */
export const changedUnshown = (queryKey: QueryKey): boolean => unshown.has(hashKey(queryKey));

function readOne(query: Query): void {
  if (query.state.fetchStatus !== 'idle') {
    owed.add(query);
    return;
  }
  if (!query.isActive()) unshown.add(query.queryHash);
  void queryClient.invalidateQueries({ queryKey: query.queryKey, exact: true });
}

cache.subscribe((event) => {
  if (event.type === 'removed') {
    due.delete(event.query);
    owed.delete(event.query);
    unshown.delete(event.query.queryHash);
  }
  // A write of the cache's own is no read.
  if (event.type === 'updated' && event.action.type === 'success' && event.action.manual !== true) unshown.delete(event.query.queryHash);
  if (event.type !== 'updated' || event.query.state.fetchStatus !== 'idle' || !owed.delete(event.query)) return;
  // Once every listener has heard the read land: the moves heard over it go onto it first.
  const { query } = event;
  queueMicrotask(() => readOne(query));
});

/** Reads the queries of each filter again. */
export function readAgain(...filters: QueryFilters[]): void {
  if (due.size === 0) {
    queueMicrotask(() => {
      const queries = [...due];
      due.clear();
      queries.forEach(readOne);
    });
  }
  for (const each of filters) for (const query of cache.findAll(each)) due.add(query);
}
