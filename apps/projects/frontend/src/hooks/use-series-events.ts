/**
 * The events of the series drawn (F164.6), a read of their own (`eventsQuery`), asked once the series
 * stands, so that they never hold the chart up: `drawn` is the state of the series drawn, so that while
 * another's is on its way the events of the one on the page stay with it, and a read of them that is
 * still under way then is cancelled, superseded as the series is. They are kept current as a figure is
 * (F160.6). A read that fails stands in the banner with its Retry (`useFailureShown`), and the events
 * read before it stay.
 */

import { useEffect } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useFailureShown } from '@/hooks/use-dashboard-view';
import { eventsQuery } from '@/lib/dashboard/queries';
import type { SeriesEvents } from '@/lib/dashboard/series-events';
import { eventsKey, type ViewState } from '@/lib/dashboard/state';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';

/** The events of the series of `drawn`, the view being at `state`; none for none, a series whose axis is no line. */
export function useSeriesEvents(drawn: ViewState | null, state: ViewState | null): SeriesEvents | null {
  const queryClient = useQueryClient();
  const key = drawn === null ? '' : eventsKey(drawn);
  const standing = drawn !== null && state !== null && eventsKey(state) === key;
  const query = useQuery({ ...eventsQuery(key), enabled: standing });
  useEffect(() => {
    if (!standing) void queryClient.cancelQueries({ queryKey: eventsQuery(key).queryKey, exact: true });
  }, [queryClient, key, standing]);
  useFailureShown(query);
  useUiStateInstrumentation('dashboard.events', { isLoading: query.isFetching, error: query.error, getReadyMetadata: () => ({ key }), getErrorMetadata: () => ({ key }) });
  if (drawn === null) return null;
  return query.data ?? (query.isError ? 'failed' : 'waiting');
}
