/**
 * The channels of Core's that a page listens to. Several parts of it can want the same one, which is asked for once and
 * taken off with the last of them. An event of a channel that nobody listens to goes nowhere, and none is kept.
 */

import type { ChannelEvent } from './words';

export type Hear = (event: ChannelEvent) => void;

export interface Listening {
  /**
   * Settles once Core has the channel. What is read from then on misses nothing: a change behind that comes as an event,
   * for as long as the stream stands.
   */
  ready: Promise<void>;
  /** From here on nothing of the channel is heard. */
  stop: () => void;
}

export interface Channels {
  listen: (channel: string, hear: Hear) => Listening;
  /** Hands an event to whoever listens to its channel. */
  hear: Hear;
}

/** `add` asks for a channel, which settles once Core has it, and `drop` has it taken off. */
export function channelsBy(add: (channel: string) => Promise<void>, drop: (channel: string) => void): Channels {
  const kept = new Map<string, { hears: Set<Hear>; ready: Promise<void> }>();
  return {
    listen: (channel, hear) => {
      const wanted = kept.get(channel) ?? { hears: new Set(), ready: add(channel) };
      kept.set(channel, wanted);
      // Its own, where one function listens twice.
      const own: Hear = (event) => {
        if (wanted.hears.has(own)) hear(event);
      };
      wanted.hears.add(own);
      return {
        ready: wanted.ready,
        stop: () => {
          if (!wanted.hears.delete(own) || wanted.hears.size > 0) return;
          kept.delete(channel);
          drop(channel);
        },
      };
    },
    hear: (event) => {
      const { hears = [] } = kept.get(event.channel) ?? {};
      // Each in a turn of its own, so that what one does wrong is an error of the page's and keeps the event from no other.
      for (const hear of hears) queueMicrotask(() => hear(event));
    },
  };
}
