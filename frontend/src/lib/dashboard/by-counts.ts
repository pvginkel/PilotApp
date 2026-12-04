/**
 * By's counts (F163.2, F154.6, F154.11): each dimension's count of values in a view's scope, the
 * view's time, drill, chips and quick filters (`scopeOf`), a task whose events come over the
 * stream, each progress update carrying one statement's counts, shown as they arrive, and the
 * result all of them. They are kept for the scope they count, under `FIGURES` by no query's read
 * (`byCountsQuery`), for as long as a tab in that scope stands, in sight or not
 * (`dashboard-screen.tsx`).
 *
 * They are asked as By's panel opens (`use-by-counts.ts`), and only where they are neither counted
 * nor being counted since a walk's event last left them stale: a close and a reopen in a scope whose
 * count runs take that count, and a change of By, the measures or the sort asks nothing. A count
 * under way is the dashboard's, not the panel's (`ByCountTasks`): it runs on as the panel closes,
 * and is cancelled once no tab stands in its scope (`cancelTask`), or as a count asked again for its
 * scope supersedes it. One under way as the stream comes back up, the first time included, is asked
 * again on it, since the server cancels a count as the stream it was asked on ends, and an answer
 * sent while no stream stood never lands.
 */

import { queryOptions, skipToken, type QueryClient, type QueryKey } from '@tanstack/react-query';
import { toApiError } from '@/lib/api/api-error';
import { api } from '@/lib/api/client';
import { FIGURES, KEPT_FROM_WRITES } from './queries';
import type { ViewState } from './state';
import { cancelTask, waitEnds, waitOn } from './task';

/** The counts kept for a scope. */
interface Counted {
  counts: Readonly<Record<string, number>>;
  /** The task that counted them ended. */
  done: boolean;
  /** Why the last count failed and when, until the next is asked. */
  failure: { error: Error; at: number } | null;
}

/** A count asked: the scope it counts, the view's state it was asked with, and its task once the start answered. */
export interface Count {
  /** Which asking it is, each its own in the page. */
  serial: number;
  scope: string;
  written: string;
  task: string | null;
}

/** A progress update's data and the task's result (`backend/app/schemas/dashboard.py`, `AttributeCountsSchema`). */
interface CountsAnswer {
  counts: { dimension: string; count: number }[];
}

const BY_COUNTS = 'by-counts';

/** What a view's By counts are counted in. */
export const scopeOf = (state: ViewState) => JSON.stringify([state.time, state.levels, state.chips, state.quickFilters]);

/** By's counts in `scope`, which `ByCountTasks` writes and no read fetches: an observer keeps them. */
export function byCountsQuery(scope: string) {
  return queryOptions<Counted>({ queryKey: [FIGURES, BY_COUNTS, scope], queryFn: skipToken, enabled: false, meta: KEPT_FROM_WRITES });
}

const isByCounts = (key: QueryKey): boolean => key[0] === FIGURES && key[1] === BY_COUNTS;

/** By's counts under way in the page, one a scope, each followed over the stream by a follower of its own (`useCountFollowed`). */
export class ByCountTasks {
  private readonly asked = new Map<string, Count>();
  private shown: readonly Count[] = [];
  private readonly listeners = new Set<() => void>();
  private serial = 0;
  private readonly queryClient: QueryClient;

  constructor(queryClient: QueryClient) {
    this.queryClient = queryClient;
  }

  /** For `useSyncExternalStore`, with `underWay`. */
  readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  /** The counts under way. */
  readonly underWay = (): readonly Count[] => this.shown;

  /** By's panel opened in `scope`: its counts asked, unless they are counted or being counted, and not stale. */
  open(scope: string, written: string, stream: string | null): void {
    const kept = this.queryClient.getQueryState(byCountsQuery(scope).queryKey);
    if (kept?.data !== undefined && !kept.isInvalidated && (kept.data.done || this.asked.has(scope))) return;
    this.ask(scope, written, stream);
  }

  /**
   * The counts of `scope` asked, `written` the view's state, on the stream `stream` where the page
   * holds one; a count under way for the scope cancelled. The counts held stay until the new arrive.
   */
  ask(scope: string, written: string, stream: string | null): void {
    this.drop(scope);
    this.serial += 1;
    const count: Count = { serial: this.serial, scope, written, task: null };
    this.put(count);
    this.queryClient.setQueryData(byCountsQuery(scope).queryKey, (was) => ({ counts: was?.counts ?? {}, done: false, failure: null }));
    this.start(count, stream).then(
      (task) => {
        // Dropped before its start answered: the task is cancelled as soon as it is known.
        if (!this.isAsked(count)) {
          cancelTask(task);
          return;
        }
        waitOn(task);
        this.put({ ...count, task });
      },
      (error: Error) => this.failed(count, error),
    );
  }

  /** The counts `answer` brings to `count`, all of them where it is `done`. */
  take(count: Count, answer: unknown, done: boolean): void {
    if (!this.isAsked(count)) return;
    const counts = Object.fromEntries(((answer as CountsAnswer | null)?.counts ?? []).map((each) => [each.dimension, each.count]));
    this.write(count.scope, (was) => ({ counts: { ...was?.counts, ...counts }, done, failure: null }));
    if (done) this.ends(count);
  }

  /** `count` failed, for `error`. */
  failed(count: Count, error: Error): void {
    if (!this.isAsked(count)) return;
    // eslint-disable-next-line no-restricted-properties -- a real timestamp: when the count failed, set against the banner's other failures
    const failure = { error, at: Date.now() };
    this.write(count.scope, (was) => ({ counts: was?.counts ?? {}, done: false, failure }));
    this.ends(count);
  }

  /** Every count under way asked again on the stream `stream`, which has come up. */
  askAgain(stream: string | null): void {
    for (const count of [...this.asked.values()]) this.ask(count.scope, count.written, stream);
  }

  /** Each count cancelled once nothing in the page keeps its scope's counts, and every count as the dashboard goes; the call that ends the watch. */
  watch(): () => void {
    const unwatch = this.queryClient.getQueryCache().subscribe((event) => {
      if (event.type !== 'observerRemoved' || !isByCounts(event.query.queryKey)) return;
      const { query } = event;
      // A tab brought into sight or put out of it keeps its scope through the observer of its other
      // form, which mounts in the same commit as the one before unmounts.
      setTimeout(() => {
        if (query.getObserversCount() === 0) this.drop(query.queryKey[2] as string);
      }, 0);
    });
    return () => {
      unwatch();
      for (const scope of [...this.asked.keys()]) this.drop(scope);
    };
  }

  private async start(count: Count, stream: string | null): Promise<string> {
    const { data, error, response } = await api.POST('/api/dashboard/counts/attributes', { params: { query: { state: count.written, request_id: stream } } });
    if (error !== undefined) throw toApiError(error, response.status);
    return data.task_id;
  }

  private isAsked(count: Count): boolean {
    return this.asked.get(count.scope)?.serial === count.serial;
  }

  /** The count under way for `scope` dropped, its task cancelled. */
  private drop(scope: string): void {
    const count = this.asked.get(scope);
    if (count === undefined) return;
    this.remove(scope);
    if (count.task !== null) cancelTask(count.task);
  }

  private ends(count: Count): void {
    const task = this.asked.get(count.scope)?.task ?? null;
    this.remove(count.scope);
    if (task !== null) waitEnds(task);
  }

  /** The counts of `scope` changed by `change`, stale still where a walk's event left them so. */
  private write(scope: string, change: (was: Counted | undefined) => Counted): void {
    const { queryKey } = byCountsQuery(scope);
    const stale = this.queryClient.getQueryState(queryKey)?.isInvalidated === true;
    this.queryClient.setQueryData(queryKey, change);
    if (stale) void this.queryClient.invalidateQueries({ queryKey, exact: true, refetchType: 'none' });
  }

  private put(count: Count): void {
    this.asked.set(count.scope, count);
    this.changed();
  }

  private remove(scope: string): void {
    this.asked.delete(scope);
    this.changed();
  }

  private changed(): void {
    this.shown = [...this.asked.values()];
    for (const listener of this.listeners) listener();
  }
}
