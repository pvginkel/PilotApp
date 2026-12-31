/**
 * Keeps a read the server tells as it moves current: its event carries the read's whole body, which
 * is written over the read, and each time the stream comes up the read is made again, which covers
 * a turn missed while it was down. Nothing waits for the stream (SSE-4).
 */

import { useEffect } from 'react';
import { useQueryClient, type QueryKey } from '@tanstack/react-query';
import type { PageEvents } from './page';

/** `queryKey` is the read's, a constant and not one made as the page draws, since each new one is another read to follow; `event` is the server's that tells it. */
export function useToldRead({ isConnected, addEventListener }: PageEvents, queryKey: QueryKey, event: string): void {
  const queryClient = useQueryClient();

  useEffect(
    () =>
      addEventListener(event, (data) => {
        // A read under way may have been answered before the turn: it is dropped, and the turn
        // written once it is (a cancelled read puts back what it found when it began).
        void queryClient.cancelQueries({ queryKey, exact: true }).then(() => queryClient.setQueryData(queryKey, data));
      }),
    [addEventListener, event, queryClient, queryKey],
  );

  useEffect(() => {
    if (isConnected) void queryClient.invalidateQueries({ queryKey, exact: true });
  }, [isConnected, queryClient, queryKey]);
}
