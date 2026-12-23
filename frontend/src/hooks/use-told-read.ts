/**
 * Keeps a read the server tells as it moves current: its event carries the read's whole body, which
 * is written over the read, and each time the stream comes up the read is made again, which covers
 * a turn missed while it was down (design 2 §6.2). Nothing waits for the stream (SSE-4).
 */

import { useEffect } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useSseContext } from '@/contexts/sse-context';

/** `hook` names the read by its generated hook's key, a read without parameters; `event` is the server's that tells it. */
export function useToldRead(hook: string, event: string): void {
  const queryClient = useQueryClient();
  const { isConnected, addEventListener } = useSseContext();

  useEffect(() => {
    const queryKey = [hook, undefined];
    return addEventListener(event, (data) => {
      // A read under way may have been answered before the turn: it is dropped, and the turn
      // written once it is (a cancelled read puts back what it found when it began).
      void queryClient.cancelQueries({ queryKey, exact: true }).then(() => queryClient.setQueryData(queryKey, data));
    });
  }, [addEventListener, event, hook, queryClient]);

  useEffect(() => {
    if (isConnected) void queryClient.invalidateQueries({ queryKey: [hook, undefined], exact: true });
  }, [hook, isConnected, queryClient]);
}
