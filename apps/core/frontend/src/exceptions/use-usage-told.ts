/**
 * Follows the week's usage for the ring, on its channel of Core's, for as long as the page is open: a phone has the ring
 * on its home alone, and it stands at the figure of now as that is back. The channel's events are those of today's app,
 * which has Agents' part until there is an Agents.
 */

import { useCallback, useState, useSyncExternalStore } from 'react';
import { useUsageTold, type PageEvents } from 'pilot-agents-ui';
import { pageStream } from '@/lib/event-stream';
import { queryClient } from '@/lib/query-client';

const CHANNEL = 'projects/usage';

export function useAgentsUsageTold(): void {
  const [hasChannel, setHasChannel] = useState(false);
  const stands = useSyncExternalStore(pageStream.state.onChange, () => pageStream.state.read() === 'stands');
  const addEventListener = useCallback<PageEvents['addEventListener']>((event, listener) => {
    const { ready, stop } = pageStream.listen(CHANNEL, ({ name, data }) => {
      if (name === event) listener(data);
    });
    // The first read, where it is under way, may have been answered before a change that came ahead of the channel: it is
    // dropped for the one that follows.
    void ready.then(() => queryClient.cancelQueries({ queryKey: ['agents'] })).then(() => setHasChannel(true));
    return stop;
  }, []);
  // The usage is read again as this turns true, which misses nothing only once Core has the channel.
  useUsageTold({ isConnected: hasChannel && stands, addEventListener });
}
