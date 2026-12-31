/** A frame's connection to the shell, over Penpal. */

import type { RouterHistory } from '@tanstack/react-router';
import { connect, WindowMessenger, type Messenger } from 'penpal';
import { frameHistory } from './history';
import { VERSION, type Arrival, type FrameWords, type Place, type ShellWords } from './words';

/** What an app in a frame has of the shell. */
export interface Frame {
  /** The history that the app gives its router. */
  history: RouterHistory;
  /** How the person came to the entry that the history is at now. */
  arrival: () => Arrival;
  /** The index of the entry at which the shell's page was loaded, as `__TSR_index` has each entry's in the history. */
  loadedAt: number;
}

/** Connects to the shell that listens at the other end of `messenger`. */
export async function connectOver(messenger: Messenger): Promise<Frame> {
  // The shell can move on while it answers, and says so before its answer is here.
  let early: Place | undefined;
  let goTo: FrameWords['goTo'] = (place) => {
    early = place;
  };
  const words: FrameWords = { goTo: (place) => goTo(place) };

  const shell = await connect<ShellWords>({ messenger, methods: words }).promise;
  const { place, loadedAt } = await shell.connect(VERSION);
  const { history, arrival, take } = frameHistory(shell, place);
  goTo = take;
  if (early !== undefined) take(early);
  return { history, arrival, loadedAt };
}

/**
 * Connects the page to the shell in whose frame it is. An app calls it as its page starts, and draws nothing before
 * it has the answer, which is all that it needs to draw. It waits for as long as the shell takes.
 */
export const connectToShell = (): Promise<Frame> => connectOver(new WindowMessenger({ remoteWindow: window.parent }));
