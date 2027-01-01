/**
 * By's counts (F163.2, F154.6, F154.11): each dimension's count of values in a view's scope, the
 * view's time, drill, chips and quick filters (`scopeKey`), a task whose events come over the
 * stream (`task.ts`), each progress update carrying one statement's counts, shown as they arrive, and the
 * result all of them. They are kept for the scope they count, under `FIGURES` by no query's read
 * (`byCountsQuery`), for as long as a tab in that scope stands, in sight or not
 * (`dashboard-screen.tsx`).
 *
 * They are asked as By's panel opens (`use-by-counts.ts`), and only where they are neither counted
 * nor being counted since a walk's event last left them stale: a close and a reopen in a scope whose
 * count runs take that count, and a change of By, the measures or the sort asks nothing. A count
 * under way is the dashboard's, not the panel's (`ByCountTasks`): it runs on as the panel closes,
 * and is cancelled once no tab stands in its scope, or as a count asked again for its
 * scope supersedes it.
 */

import { queryOptions, skipToken, type QueryClient, type QueryKey } from '@tanstack/react-query';
import { toApiError } from '@/lib/api/api-error';
import { api } from '@/lib/api/client';
import { FIGURES, KEPT_FROM_WRITES } from './queries';
import { taskAnswer } from './task';

/** The counts kept for a scope. */
interface Counted {
  counts: Readonly<Record<string, number>>;
  /** The task that counted them ended. */
  done: boolean;
  /** Why the last count failed and when, until the next is asked. */
  failure: { error: Error; at: number } | null;
}

/** A progress update's data and the task's result (`backend/app/schemas/dashboard.py`, `AttributeCountsSchema`). */
interface CountsAnswer {
  counts: { dimension: string; count: number }[];
}

const BY_COUNTS = 'by-counts';

/** By's counts in `scope`, which `ByCountTasks` writes and no read fetches: an observer keeps them. */
export function byCountsQuery(scope: string) {
  return queryOptions<Counted>({ queryKey: [FIGURES, BY_COUNTS, scope], queryFn: skipToken, enabled: false, meta: KEPT_FROM_WRITES });
}

const isByCounts = (key: QueryKey): boolean => key[0] === FIGURES && key[1] === BY_COUNTS;

/** By's counts under way in the page, one a scope. */
export class ByCountTasks {
  /** What ends each count under way, by its scope. */
  private readonly asked = new Map<string, AbortController>();
  private readonly queryClient: QueryClient;

  constructor(queryClient: QueryClient) {
    this.queryClient = queryClient;
  }

  /** By's panel opened in `scope`: its counts asked, unless they are counted or being counted, and not stale. */
  open(scope: string): void {
    const kept = this.queryClient.getQueryState(byCountsQuery(scope).queryKey);
    if (kept?.data !== undefined && !kept.isInvalidated && (kept.data.done || this.asked.has(scope))) return;
    this.ask(scope);
  }

  /** The counts of `scope` asked, a count under way for the scope cancelled. The counts held stay until the new arrive. */
  ask(scope: string): void {
    this.drop(scope);
    const count = new AbortController();
    this.asked.set(scope, count);
    this.queryClient.setQueryData(byCountsQuery(scope).queryKey, (was) => ({ counts: was?.counts ?? {}, done: false, failure: null }));
    const isAsked = () => this.asked.get(scope) === count;
    taskAnswer<unknown>({
      signal: count.signal,
      start: async (request_id) => {
        const { data, error, response } = await api.POST('/api/projects/ui/dashboard/counts/attributes', { params: { query: { state: scope, request_id } } });
        if (error !== undefined) throw toApiError(error, response.status);
        return data.task_id;
      },
      onProgress: (answer) => this.take(scope, answer, false),
    }).then(
      (answer) => {
        if (!isAsked()) return;
        this.asked.delete(scope);
        this.take(scope, answer, true);
      },
      (error: Error) => {
        if (!isAsked()) return;
        this.asked.delete(scope);
        // eslint-disable-next-line no-restricted-properties -- a real timestamp: when the count failed, set against the banner's other failures
        const failure = { error, at: Date.now() };
        this.write(scope, (was) => ({ counts: was?.counts ?? {}, done: false, failure }));
      },
    );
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

  /** The count under way for `scope` dropped, its task cancelled. */
  private drop(scope: string): void {
    const count = this.asked.get(scope);
    this.asked.delete(scope);
    count?.abort();
  }

  /** The counts `answer` brings to `scope`, all of them where it is `done`. */
  private take(scope: string, answer: unknown, done: boolean): void {
    const counts = Object.fromEntries(((answer as CountsAnswer | null)?.counts ?? []).map((each) => [each.dimension, each.count]));
    this.write(scope, (was) => ({ counts: { ...was?.counts, ...counts }, done, failure: null }));
  }

  /** The counts of `scope` changed by `change`, stale still where a walk's event left them so. */
  private write(scope: string, change: (was: Counted | undefined) => Counted): void {
    const { queryKey } = byCountsQuery(scope);
    const stale = this.queryClient.getQueryState(queryKey)?.isInvalidated === true;
    this.queryClient.setQueryData(queryKey, change);
    if (stale) void this.queryClient.invalidateQueries({ queryKey, exact: true, refetchType: 'none' });
  }
}
