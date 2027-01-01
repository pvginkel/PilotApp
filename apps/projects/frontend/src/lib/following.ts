/**
 * Following channels of Core's: what is done at each of their events, and when it is known that none is missed. A part of the
 * page that follows some reads what it shows by itself as it opens, and again each time it is told that they are `live`.
 *
 * What came before Core had a channel, or while the stream was broken, is lost. Core breaks every page's stream as the app's
 * server comes up again, and the stream is back before that server can be reached, so `live` waits then until it answers.
 */

import type { Frame, Listening } from 'pilot-core-frame';

/** What is done at each event of a channel's, by the event's name; nothing at one with no name here. */
export type Hears = Readonly<Record<string, (data: unknown) => void>>;

export interface Following {
  hears: Hears;
  /**
   * From here on nothing is missed: Core has the channels, the first time, or the stream is `back` after it was broken. What
   * is read now holds all that is not heard.
   */
  live: (back: boolean) => void;
  /** The stream is broken: what comes until `live` is lost. */
  lost?: () => void;
}

/** Follows channels from the call on, until the function that it returns is called. */
export type Follow = (channels: readonly string[], following: Following) => () => void;

/** What the page follows a channel by: the shell's stream, and whether the page's server `answers`, which settles once it does. */
interface Stream extends Pick<Frame, 'stream'> {
  listen: (channel: string, hears: Hears) => Listening;
  answers: () => Promise<void>;
}

export function followOn({ listen, stream, answers }: Stream): Follow {
  return (channels, { hears, live, lost }) => {
    let there = false;
    let over = false;
    let back = !stream.read();
    // Counts the stream's breaks and returns: an answer that was waited for under an earlier one says nothing of this one.
    let turn = 0;
    const nowLive = () => {
      const waited = turn;
      void (back ? answers() : Promise.resolve()).then(() => {
        if (over || waited !== turn) return;
        live(back);
        back = false;
      });
    };
    const listenings = channels.map((channel) => listen(channel, hears));
    void Promise.all(listenings.map(({ ready }) => ready)).then(() => {
      there = true;
      if (!over && stream.read()) nowLive();
    });
    const unwatch = stream.onChange(() => {
      turn += 1;
      if (!stream.read()) {
        back = true;
        lost?.();
      } else if (there) nowLive();
    });
    return () => {
      over = true;
      unwatch();
      for (const { stop } of listenings) stop();
    };
  };
}
