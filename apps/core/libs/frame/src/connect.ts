/** A frame's connection to the shell, over Penpal. */

import type { RouterHistory } from '@tanstack/react-router';
import { connect, WindowMessenger, type Messenger } from 'penpal';
import { frameHistory } from './history';
import { addressAt, type AppRoutes } from './routes';
import { told, type Told } from './told';
import { VERSION, type Arrival, type FrameWords, type Place, type ShellWords } from './words';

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
}

/** Connects to the shell that listens at the other end of `messenger`. */
export async function connectOver(messenger: Messenger): Promise<Frame> {
  // The shell can go on while it answers, and says so before its answer is here. What came so is the newer.
  const early: { place?: Place; shown?: boolean } = {};
  let words: FrameWords = {
    goTo: (place) => void (early.place = place),
    show: (shown) => void (early.shown = shown),
  };
  const methods: FrameWords = { goTo: (place) => words.goTo(place), show: (shown) => words.show(shown) };

  const shell = await connect<ShellWords>({ messenger, methods }).promise;
  const welcome = await shell.connect(VERSION);
  const { history, arrival, take } = frameHistory(shell, welcome.place);
  const { tell, ...shown } = told(early.shown ?? welcome.shown);
  words = { goTo: take, show: tell };
  if (early.place !== undefined) take(early.place);
  return { history, arrival, loadedAt: welcome.loadedAt, shown };
}

/**
 * Connects the page to the shell in whose frame it is. An app calls it as its page starts, and draws nothing before
 * it has the answer, which is all that it needs to draw. It waits for as long as the shell takes. A page that somebody
 * opened by itself gets none: it leads the browser to the same address under the shell.
 */
export function connectToShell(routes: AppRoutes): Promise<Frame> {
  if (window.parent !== window) return connectOver(new WindowMessenger({ remoteWindow: window.parent }));
  const { pathname, search, hash } = window.location;
  window.location.replace(addressAt(routes, pathname + search + hash));
  return new Promise(() => {});
}
