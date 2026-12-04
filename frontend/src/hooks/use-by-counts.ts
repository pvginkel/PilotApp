/**
 * By's counts in the page (`by-counts.ts`): asked as By's panel opens (`useByCounts`), and kept and
 * followed by the dashboard (`useByCountTasks`), each count under way over the stream by a follower
 * of its own (`useCountFollowed`), so that a count outlives the panel that asked it. A count that
 * fails stands in the banner with its Retry while the panel is open.
 */

import { createContext, useCallback, useContext, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useSseContext } from '@/contexts/sse-context';
import { ReadFailures } from '@/hooks/use-dashboard-view';
import { useSSETask } from '@/hooks/use-sse-task';
import { ByCountTasks, byCountsQuery, scopeOf, type Count } from '@/lib/dashboard/by-counts';
import { withoutLook, type ViewState } from '@/lib/dashboard/state';

/** The dashboard's By's counts under way, for By's panel. */
export const ByCounts = createContext<ByCountTasks | null>(null);

/** The dashboard's By's counts under way, each asked again on the stream as it comes back up. */
export function useByCountTasks(): ByCountTasks {
  const queryClient = useQueryClient();
  const [tasks] = useState(() => new ByCountTasks(queryClient));
  useEffect(() => tasks.watch(), [tasks]);
  const { isConnected, requestId } = useSseContext();
  // Whether the stream stood at its last change.
  const standing = useRef(isConnected);
  useEffect(() => {
    const cameUp = isConnected && !standing.current;
    standing.current = isConnected;
    if (cameUp) tasks.askAgain(requestId);
  }, [tasks, isConnected, requestId]);
  return tasks;
}

/** The count `count` followed over the stream, from its task's id on, until it ends or the dashboard drops it. */
export function useCountFollowed(tasks: ByCountTasks, count: Count): void {
  const onProgress = useCallback((_message: string, _percentage?: number, data?: Record<string, unknown> | null) => tasks.take(count, data, false), [tasks, count]);
  const onResult = useCallback((data: unknown) => tasks.take(count, data, true), [tasks, count]);
  const onError = useCallback((message: string) => tasks.failed(count, new Error(message)), [tasks, count]);
  const { subscribeToTask, unsubscribe } = useSSETask({ onProgress, onResult, onError });
  useEffect(() => {
    if (count.task === null) return;
    subscribeToTask(count.task);
    return unsubscribe;
  }, [count.task, subscribeToTask, unsubscribe]);
}

/** By's counts of the view `state`, those come so far, by dimension, asked as By's panel opens. */
export function useByCounts(state: ViewState): ReadonlyMap<string, number> {
  const tasks = useContext(ByCounts)!;
  const stand = useContext(ReadFailures)!;
  const reader = useId();
  const scope = scopeOf(state);
  // The view's state and the stream the page holds, read as a count is asked: a change of By, the
  // measures or the sort, or a new stream, asks nothing.
  const { isConnected, requestId } = useSseContext();
  const written = useRef('');
  const stream = useRef<string | null>(null);
  useLayoutEffect(() => {
    written.current = withoutLook(state);
    stream.current = isConnected ? requestId : null;
  });
  const held = useQuery(byCountsQuery(scope)).data;
  useEffect(() => tasks.open(scope, written.current, stream.current), [tasks, scope]);
  const failure = held?.failure ?? null;
  useEffect(
    () => stand(reader, failure === null ? null : { ...failure, retry: () => tasks.ask(scope, written.current, stream.current) }),
    [stand, reader, failure, tasks, scope],
  );
  useEffect(() => () => stand(reader, null), [stand, reader]);

  return useMemo(() => new Map(Object.entries(held?.counts ?? {})), [held]);
}
