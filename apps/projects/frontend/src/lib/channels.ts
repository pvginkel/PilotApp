/**
 * What the page hears of its server as it happens: the events of Core's channels (`channel-names.ts`), by the one stream of
 * the shell's page (pilot-core-frame). Each part of the page follows the channels of what it shows, for as long as it shows
 * it (`following.ts`). Nothing waits for the stream.
 */

import type { ChannelEvent, Listening } from 'pilot-core-frame';
import { retryDelay } from 'pilot-core-frame/retry-delay';
import { api } from '@/lib/api/generated/client';
import { isTestMode } from '@/lib/config/test-mode';
import { followOn, type Follow, type Hears } from '@/lib/following';
import { frame } from '@/lib/frame';
import { emitTestEvent } from '@/lib/test/event-emitter';

let asking: Promise<void> | null = null;

/** Settles once the page's server answers, asked until it does, by a small read of its own. All that wait at a time wait for one. */
function serverAnswers(): Promise<void> {
  asking ??= untilAnswered().finally(() => (asking = null));
  return asking;
}

async function untilAnswered(): Promise<void> {
  for (let attempt = 1; ; attempt += 1) {
    try {
      const { response } = await api.GET('/api/projects/ui/conditions');
      // What stands before a server that is away answers for it, with a status of these.
      if (response.status < 500) return;
    } catch (error) {
      if (!(error instanceof TypeError)) throw error;
    }
    await new Promise((resolve) => setTimeout(resolve, retryDelay(attempt)));
  }
}

/** The event that the tests were told of last: each listener to its channel is handed the same one. */
let toldOf: ChannelEvent | null = null;

/** Hears a channel from the call on; what it answers says when Core has the channel, and ends it. */
function listen(channel: string, hears: Hears): Listening {
  return frame().listen(channel, (event) => {
    if (event !== toldOf) emitTestEvent({ kind: 'sse', streamId: event.name, phase: 'message', event: event.name, data: event.data });
    toldOf = event;
    hears[event.name]?.(event.data);
  });
}

/** What the page follows, each with whether it is live, for the tests to wait on. */
const followed = new Set<FollowedChannels>();
if (isTestMode()) window.__followedChannels = () => [...followed];

/** Follows channels of the page's server, which the page shows something of. */
export const follow: Follow = (channels, { hears, live, lost }) => {
  const own: FollowedChannels = { channels, live: false };
  followed.add(own);
  const unfollow = followOn({ listen, stream: frame().stream, answers: serverAnswers })(channels, {
    hears,
    live: (back) => {
      own.live = true;
      live(back);
    },
    lost: () => {
      own.live = false;
      lost?.();
    },
  });
  return () => {
    followed.delete(own);
    unfollow();
  };
};
