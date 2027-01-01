/**
 * The frames of the apps, each made as its app is first shown and there for as long as the page is open: which app
 * is shown, which have a frame, where each is to be, how it stands with it, and what its page wants of this one. That is
 * kept with the frame, so that the page draws it for the frame that shows, and for no other.
 */

import { useState } from 'react';
import type { AllWants, Place, Way } from 'pilot-core-frame';
import { usePlace } from '@/lib/address';
import { appAt, type ListedApp } from '@/lib/apps';

/** An app's page is opening, can be seen, as it has connected and said what it wants, or cannot after the time that one has. */
export type Standing = 'opening' | 'open' | 'silent';

/** What an app's page takes of this one, once it has connected. */
interface AppPage {
  /** Asks it where a press on the entry of this address leads; nothing where it doesn't say. */
  askWay: (entry: string) => Promise<Way | undefined>;
  /** Tells it of a press on the page's own parts, beside its modal dialog. */
  pressBeside: () => void;
  /** Whether it is saving something at this moment. */
  isSaving: () => boolean;
}

export interface AppFrame {
  app: ListedApp;
  /** Where the app is to be: the newest place of the browser's history at which it was shown. */
  place: Place;
  standing: Standing;
  /** One that has connected. */
  page?: AppPage;
  /** What it wants of this page while it is shown; none before it can be seen. */
  wants?: AllWants;
  /** Which of its frames this is, from 1: another one takes its place where the page in it was not the app's. */
  attempt: number;
  /** Whether its page has a call under way for so long that the connection counts as slow. */
  slow: boolean;
  /** Whether its page has asked to be loaded again. */
  reloadOwed: boolean;
  /** The place at which it last was. */
  reloadedAt?: Place;
}

export interface Frames {
  all: AppFrame[];
  /** That of the app that is shown; none while the page shows one of its own. */
  shown: AppFrame | undefined;
  /** An app's page has connected. */
  connected: (app: ListedApp, page: AppPage) => void;
  /** It has gone out of its frame by itself, as one that is loaded again there. Whatever comes has to connect first. */
  left: (app: ListedApp) => void;
  /** It says what it wants, the first time as it can be seen. */
  wants: (app: ListedApp, wants: AllWants) => void;
  /** It is late with that. */
  late: (app: ListedApp) => void;
  /** Its page says whether a call of its own is slow. */
  slow: (app: ListedApp, slow: boolean) => void;
  /** It asks to be loaded again. */
  oweReload: (app: ListedApp) => void;
  /** Puts a new frame in the place of an app's, which stands as it did unless `standing` says how. */
  again: (app: ListedApp, standing?: Standing) => void;
  /** Does so for an app that asked for it, which is told of its place that it was loaded again there. */
  reload: (app: ListedApp) => void;
  /** Its page says things of another version, and gets no answer; `reloads` where that has the whole page loaded again. */
  misfit: (app: ListedApp, reloads: boolean) => void;
}

/** What a page said goes with it. */
const UNSAID = { page: undefined, wants: undefined, slow: false, reloadOwed: false } satisfies Partial<AppFrame>;

/** A frame in the place of this one, whose page is to open. */
const another = ({ attempt }: AppFrame, standing: Standing) => ({ ...UNSAID, attempt: attempt + 1, standing }) satisfies Partial<AppFrame>;

/** The frames, with that of the app at the page's address shown. */
export function useFrames(): Frames {
  const [all, setAll] = useState<AppFrame[]>([]);
  const place = usePlace();
  const app = appAt(place.href);
  const shown = all.find((frame) => frame.app === app);
  if (app !== undefined && shown?.place !== place) {
    setAll(shown ? all.map((frame) => (frame === shown ? { ...frame, place } : frame)) : [...all, { app, place, standing: 'opening', attempt: 1, slow: false, reloadOwed: false }]);
  }
  const change = (app: ListedApp, part: (frame: AppFrame) => Partial<AppFrame>) =>
    setAll((all) => all.map((frame) => (frame.app === app ? { ...frame, ...part(frame) } : frame)));
  // By a word of its page's. The last words of one that has left can come after it, and count no more.
  const say = (app: ListedApp, said: Partial<AppFrame>) => change(app, ({ page }) => (page === undefined ? {} : said));
  return {
    all,
    shown,
    connected: (app, page) => change(app, () => ({ standing: 'opening', page })),
    left: (app) => change(app, () => ({ ...UNSAID, standing: 'opening' })),
    wants: (app, wants) => say(app, { standing: 'open', wants }),
    late: (app) => change(app, () => ({ standing: 'silent' })),
    slow: (app, slow) => say(app, { slow }),
    oweReload: (app) => say(app, { reloadOwed: true }),
    again: (app, standing) => change(app, (frame) => another(frame, standing ?? frame.standing)),
    reload: (app) => change(app, (frame) => ({ ...another(frame, 'opening'), reloadedAt: frame.place })),
    // One that counts as silent already stays so, or its words would go and come at each attempt.
    misfit: (app, reloads) => change(app, ({ standing }) => ({ ...UNSAID, standing: reloads && standing !== 'silent' ? 'opening' : 'silent' })),
  };
}
