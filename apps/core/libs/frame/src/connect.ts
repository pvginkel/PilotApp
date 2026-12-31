/** A frame's connection to the shell, over Penpal. */

import type { RouterHistory } from '@tanstack/react-router';
import { connect, WindowMessenger, type Messenger } from 'penpal';
import { channelsBy, type Channels } from './channels';
import { frameHistory } from './history';
import { addressAt, type AppRoutes } from './routes';
import { callTimes, type CallTimes } from './slow-calls';
import { told, type Told } from './told';
import { VERSION, type Arrival, type FrameWords, type Place, type ShellWords, type Way } from './words';

/** What an app says of a press on an entry of its own, by the entry's address; nothing where it has no way of its own. */
type WayTo = (entry: string) => Way | undefined;

/** What an app in a frame has of the shell. */
export interface Frame {
  /** The history that the app gives its router. */
  history: RouterHistory;
  /** How the person came to the entry that the history is at now. */
  arrival: () => Arrival;
  /** The index of the entry at which the shell's page was loaded, as `__TSR_index` has each entry's in the history. */
  loadedAt: number;
  /** Whether the frame is shown. */
  shown: Told<boolean>;
  /**
   * From here on `wayTo` says where a press on an entry of the app's leads, whether or not the frame is shown; returns
   * its removal. An app that has none leaves each to the shell.
   */
  onEntry: (wayTo: WayTo) => () => void;
  /** Listens to a channel of Core's from here on, whether or not the frame is shown. */
  listen: Channels['listen'];
  /**
   * Whether the page's stream stands. An event that comes while it is broken is lost, so an app reads its data again
   * each time it is back.
   */
  stream: Told<boolean>;
  /** The answer to a call of the app's, which has the shell show a slow connection where it takes too long. */
  timed: CallTimes['timed'];
}

/** Connects the app at `address` to the shell that listens at the other end of `messenger`. */
export async function connectOver(messenger: Messenger, address: string): Promise<Frame> {
  // The shell can go on while it answers, and says so before its answer is here. What came so is the newer.
  const early: { place?: Place; shown?: boolean; stream?: boolean } = {};
  let words: Pick<FrameWords, 'goTo' | 'show' | 'stream'> = {
    goTo: (place) => void (early.place = place),
    show: (shown) => void (early.shown = shown),
    stream: (stands) => void (early.stream = stands),
  };
  let wayTo: WayTo | undefined;
  const methods: FrameWords = {
    goTo: (place) => words.goTo(place),
    show: (shown) => words.show(shown),
    wayTo: (entry) => wayTo?.(entry),
    hear: (event) => channels.hear(event),
    stream: (stands) => words.stream(stands),
  };

  const shell = await connect<ShellWords>({ messenger, methods }).promise;
  const channels = channelsBy(
    (channel) => shell.listen(channel),
    (channel) => void shell.unlisten(channel),
  );
  const welcome = await shell.connect(VERSION);
  const { history, arrival, take } = frameHistory(shell, address, welcome.place);
  const { tell, ...shown } = told(early.shown ?? welcome.shown);
  const { tell: tellStream, ...stream } = told(early.stream ?? welcome.stream);
  words = { goTo: take, show: tell, stream: tellStream };
  if (early.place !== undefined) take(early.place);
  const onEntry = (said: WayTo) => {
    wayTo = said;
    return () => void (wayTo = undefined);
  };
  const { timed, slow } = callTimes();
  slow.onChange(() => void shell.slow(slow.read()));
  return { history, arrival, loadedAt: welcome.loadedAt, shown, onEntry, listen: channels.listen, stream, timed };
}

/**
 * Connects the page to the shell in whose frame it is. An app calls it as its page starts, and draws nothing before
 * it has the answer, which is all that it needs to draw. It waits for as long as the shell takes. A page that somebody
 * opened by itself gets none: it leads the browser to the same address under the shell.
 */
export function connectToShell(routes: AppRoutes): Promise<Frame> {
  if (window.parent !== window) return connectOver(new WindowMessenger({ remoteWindow: window.parent }), routes.address);
  const { pathname, search, hash } = window.location;
  window.location.replace(addressAt(routes, pathname + search + hash));
  return new Promise(() => {});
}
