/**
 * The frames of the apps, each made as its app is first shown and there for as long as the page is open: which app
 * is shown, which have a frame, where each is to be, and how it stands with it.
 */

import { useState, useSyncExternalStore } from 'react';
import type { Place } from 'pilot-core-frame';
import { browserHistory, placeNow } from '@/lib/address';
import { appAt, type ListedApp } from '@/lib/apps';

/** An app's page is opening, has connected, or has not in the time that one has. */
export type Standing = 'opening' | 'open' | 'silent';

export interface AppFrame {
  app: ListedApp;
  /** Where the app is to be: the newest place of the browser's history at which it was shown. */
  place: Place;
  standing: Standing;
  /** Which of its frames this is, from 1: another one takes its place where the page in it was not the app's. */
  attempt: number;
}

interface Frames {
  all: AppFrame[];
  /** That of the app that is shown; none while the page shows one of its own. */
  shown: AppFrame | undefined;
  /** An app's page has connected, or is late with it. */
  stands: (app: ListedApp, standing: Standing) => void;
  /** Puts a new frame in the place of an app's, which stands as it did unless `standing` says how. */
  again: (app: ListedApp, standing?: Standing) => void;
}

/** The frames, with that of the app at the page's address shown. */
export function useFrames(): Frames {
  const [all, setAll] = useState<AppFrame[]>([]);
  const move = useSyncExternalStore(browserHistory.subscribe, () => placeNow().move);
  const app = appAt(browserHistory.location.pathname);
  const shown = all.find((frame) => frame.app === app);
  if (app !== undefined && shown?.place.move !== move) {
    const place = placeNow();
    setAll(shown ? all.map((frame) => (frame === shown ? { ...frame, place } : frame)) : [...all, { app, place, standing: 'opening', attempt: 1 }]);
  }
  const change = (app: ListedApp, part: (frame: AppFrame) => Partial<AppFrame>) =>
    setAll((all) => all.map((frame) => (frame.app === app ? { ...frame, ...part(frame) } : frame)));
  return {
    all,
    shown,
    stands: (app, standing) => change(app, () => ({ standing })),
    again: (app, standing) => change(app, (frame) => ({ attempt: frame.attempt + 1, standing: standing ?? frame.standing })),
  };
}
