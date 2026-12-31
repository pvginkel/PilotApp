/**
 * What stands now, as Core has it of every app (apps/core/docs/what-stands.md): the entries of the navigation at which
 * the signed-in person has a dot, by the words that the apps gave, and the conditions of the gold bar, the heaviest
 * first. Both are read from the page's load, whether or not an app's frame was ever made, and again at each word on
 * their channel and each time the page's stream is back, since nobody tells of what changed while it was gone.
 */

import { useEffect } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useGetBadges, useGetConditions } from '@/lib/api/generated/hooks';
import type { Condition } from '@/lib/conditions';
import { pageStream } from '@/lib/event-stream';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';

const NONE: never[] = [];

interface Standing {
  dots: readonly string[];
  conditions: Condition[];
}

/** What stands for the person with this handle; nothing for one who hasn't chosen theirs yet. */
export function useStanding(handle: string | null): Standing {
  const enabled = handle !== null;
  const badges = useGetBadges(undefined, { enabled });
  const conditions = useGetConditions(undefined, { enabled });
  useReadAgain('getBadges', enabled ? `core/badges/${handle}` : null);
  useReadAgain('getConditions', enabled ? 'core/conditions' : null);
  useUiStateInstrumentation('shell.badges', { isLoading: enabled && badges.isPending, error: badges.error });
  useUiStateInstrumentation('shell.conditions', { isLoading: enabled && conditions.isPending, error: conditions.error });
  return { dots: badges.data?.entries ?? NONE, conditions: conditions.data?.conditions ?? NONE };
}

/** Has the read under this key, its generated hook's, made again as Core's channel says that something changed. */
function useReadAgain(key: string, channel: string | null): void {
  const queryClient = useQueryClient();
  useEffect(() => {
    if (channel === null) return undefined;
    const queryKey = [key];
    // One that is under way may have been answered before the change, and is dropped.
    const read = () => void queryClient.cancelQueries({ queryKey }).then(() => queryClient.invalidateQueries({ queryKey }));
    let isListening = false;
    const { ready, stop } = pageStream.listen(channel, read);
    void ready.then(() => {
      isListening = true;
      read();
    });
    const stopWatching = pageStream.state.onChange(() => {
      if (isListening && pageStream.state.read() === 'stands') read();
    });
    return () => {
      stopWatching();
      stop();
    };
  }, [queryClient, key, channel]);
}
