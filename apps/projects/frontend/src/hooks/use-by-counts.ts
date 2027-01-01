/**
 * By's counts in the page (`by-counts.ts`): asked as By's panel opens (`useByCounts`), and kept by the
 * dashboard (`useByCountTasks`), so that a count outlives the panel that asked it. A count that
 * fails stands in the banner with its Retry while the panel is open.
 */

import { createContext, useContext, useEffect, useId, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ReadFailures } from '@/hooks/use-dashboard-view';
import { ByCountTasks, byCountsQuery } from '@/lib/dashboard/by-counts';
import { scopeKey, type ViewState } from '@/lib/dashboard/state';

/** The dashboard's By's counts under way, for By's panel. */
export const ByCounts = createContext<ByCountTasks | null>(null);

/** The dashboard's By's counts under way. */
export function useByCountTasks(): ByCountTasks {
  const queryClient = useQueryClient();
  const [tasks] = useState(() => new ByCountTasks(queryClient));
  useEffect(() => tasks.watch(), [tasks]);
  return tasks;
}

/** By's counts of the view `state`, those come so far, by dimension, asked as By's panel opens. */
export function useByCounts(state: ViewState): ReadonlyMap<string, number> {
  const tasks = useContext(ByCounts)!;
  const stand = useContext(ReadFailures)!;
  const reader = useId();
  const scope = scopeKey(state);
  const held = useQuery(byCountsQuery(scope)).data;
  useEffect(() => tasks.open(scope), [tasks, scope]);
  const failure = held?.failure ?? null;
  useEffect(() => stand(reader, failure === null ? null : { ...failure, retry: () => tasks.ask(scope) }), [stand, reader, failure, tasks, scope]);
  useEffect(() => () => stand(reader, null), [stand, reader]);

  return useMemo(() => new Map(Object.entries(held?.counts ?? {})), [held]);
}
