/**
 * The dashboard kept current (F160.6): the collector's walk ends with `collection_changed` where it
 * published something (`backend/app/services/walk_service.py`), and every query of the record's
 * figures (`FIGURES`) is then stale. Those the screen shows are read again in place, their answers
 * drawn until the new arrive, whichever of the app's screens shows; the rest are read once a screen
 * shows them again. A page that is hidden, its tab or its frame alone (`page-in-view.ts`), reads
 * nothing until it shows. A read under way when the event comes may have been answered before the
 * walk's rows: it lands, and is read again then, so that walks closer together than a read takes never
 * keep one from landing. A figure that has never been answered, its read refused, waits for its Retry.
 *
 * The figures are read again too as the event begins to be heard, and each time the stream is back
 * (`channels.ts`). A read whose answer comes over the stream (`OVER_STREAM`), a task's, and is under
 * way then is left alone: it is asked for only once that is heard, and again by itself (`task.ts`).
 * The channel of these tasks is heard here for as long as the dashboard is drawn, so that none waits for it.
 */

import { useEffect } from 'react';
import { useQueryClient, type Query } from '@tanstack/react-query';
import { COLLECTION } from '@/lib/channel-names';
import { follow } from '@/lib/channels';
import { FIGURES, OVER_STREAM } from '@/lib/dashboard/queries';
import { TASKS } from '@/lib/dashboard/task';
import { PAGE_IN_VIEW } from '@/lib/page-in-view';

export function useWalkReads(): void {
  const queryClient = useQueryClient();

  useEffect(() => {
    const cache = queryClient.getQueryCache();
    const owed = new Set<Query>();
    const stale = (query: Query) => queryClient.invalidateQueries({ queryKey: query.queryKey, exact: true, refetchType: PAGE_IN_VIEW.read() ? 'active' : 'none' });
    const overStream = (query: Query) => query.state.fetchStatus !== 'idle' && query.meta?.[OVER_STREAM] === true;
    const readOne = (query: Query) => {
      if (query.state.fetchStatus !== 'idle') {
        owed.add(query);
        return;
      }
      if (query.state.data === undefined) return;
      void stale(query);
    };
    const unwatch = cache.subscribe((event) => {
      if (event.type === 'removed') owed.delete(event.query);
      if (event.type !== 'updated' || event.query.state.fetchStatus !== 'idle' || !owed.delete(event.query)) return;
      const { query } = event;
      queueMicrotask(() => readOne(query));
    });
    // A query with no data is always stale: one whose read was refused is passed over, as readOne does.
    const answeredOrUnrefused = (query: Query) => query.state.data !== undefined || query.state.status !== 'error';
    const shown = () => {
      if (PAGE_IN_VIEW.read()) void queryClient.refetchQueries({ queryKey: [FIGURES], type: 'active', stale: true, predicate: answeredOrUnrefused }, { cancelRefetch: false });
    };
    const stopLooking = PAGE_IN_VIEW.onChange(shown);
    const unfollow = follow([COLLECTION, TASKS], {
      hears: { collection_changed: () => cache.findAll({ queryKey: [FIGURES] }).forEach(readOne) },
      live: () => cache.findAll({ queryKey: [FIGURES], predicate: (query) => !overStream(query) }).forEach(readOne),
    });
    return () => {
      unfollow();
      unwatch();
      stopLooking();
      owed.clear();
    };
  }, [queryClient]);
}
