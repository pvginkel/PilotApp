/**
 * What stands now, as Core has it of every app (apps/core/docs/what-stands.md): the entries of the navigation at which
 * the signed-in person has a dot, by the words that the apps gave, and the conditions of the gold bar, the heaviest
 * first. Both are read from the page's load, whether or not an app's frame was ever made, and again at each word on
 * their channel and each time the page's stream is back, since nobody tells of what changed while it was gone. Their
 * ui_state events, `shell.badges`' and `shell.conditions`', are ready once each was read with its channel there: from
 * then on the page reads neither but where something changed.
 */

import { useEffect } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useGetBadges, useGetConditions } from '@/lib/api/generated/hooks';
import type { Condition } from '@/lib/conditions';
import { pageStream } from '@/lib/event-stream';
import { beginUiState, endUiState } from '@/lib/test/ui-state';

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
  useReadAgain('getBadges', enabled ? `core/badges/${handle}` : null, 'shell.badges');
  useReadAgain('getConditions', enabled ? 'core/conditions' : null, 'shell.conditions');
  return { dots: badges.data?.entries ?? NONE, conditions: conditions.data?.conditions ?? NONE };
}

/** Has the read under this key, its generated hook's, made again as Core's channel says that something changed. */
function useReadAgain(key: string, channel: string | null, scope: string): void {
  const queryClient = useQueryClient();
  useEffect(() => {
    if (channel === null) return undefined;
    const queryKey = [key];
    // One that is under way may have been answered before the change, and is dropped.
    const read = () => queryClient.cancelQueries({ queryKey }).then(() => queryClient.invalidateQueries({ queryKey }));
    let hasChannel = false;
    let isOver = false;
    beginUiState(scope);
    const { ready, stop } = pageStream.listen(channel, () => void read());
    void ready.then(async () => {
      if (isOver) return;
      hasChannel = true;
      await read();
      endUiState(scope);
    });
    const stopWatching = pageStream.state.onChange(() => {
      if (hasChannel && pageStream.state.read() === 'stands') void read();
    });
    return () => {
      isOver = true;
      stopWatching();
      stop();
    };
  }, [queryClient, key, channel, scope]);
}
