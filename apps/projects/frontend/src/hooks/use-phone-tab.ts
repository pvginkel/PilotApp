/**
 * The phone's tab and the views pushed over it (F98.3 to F98.5), kept in the browser's history
 * entry and nothing of it in the browser's storage, so that Back and a reload find them. A
 * project's Timeline's entry, at its own address or at an item's or a block's the Timeline goes to,
 * lies on the home's (`use-phone-home.ts`), so that Back from the Timeline, and the head's arrow
 * from any tab, show the home, never the project before. Such an address followed on the project's
 * screen, from any tab or view, goes back to the Timeline's entry and takes its place there, as a
 * tab's change takes the views off; reached cold — a notification's link among them, or a reload of
 * an item's document's view, which then shows the Timeline at the item — it has the home's put
 * under it, and so has one followed where the way back to the Timeline's entry would leave the page
 * for an earlier one's, which loads afresh; what such an address lands on, it lands on once it has
 * taken that place. Leaving the Timeline, or a draft's Chat in its place,
 * is an entry of its own, pushed over the Timeline's; a change between the other tabs replaces it,
 * so that Back from any of them shows the Timeline, and on the Timeline Back is the browser's own.
 * An entry that keeps no tab shows the Timeline, and every address gone to keeps none: a project
 * opens on its Timeline, always, and a draft on its Chat. A view, an address the project's route
 * opens over its screen, is an entry of its own, pushed over the one it was opened from, whose tab
 * it keeps under it, a view over a view on top of it; Back takes it off. An item's document's view
 * stands at the item's link (`use-landing.ts`). A view's address reached
 * cold — a link from another app, a typed address — lies over the project's Timeline, entries of
 * the home and the Timeline put under it, so that Back lands there and then on the home. A view is
 * kept by its path within the project (`project-paths.ts`), the same at each of the project's
 * addresses. An entry of Chat's at the project's path, `#chat/…` after it, is Chat's, which says
 * where it lies itself. The panel the desktop keeps per project is neither read nor changed.
 * A view keeps its scroll while another lies over it, as long as the page (R22): Back finds it
 * where it was left, and a view opened afresh, or reloaded, starts at its top. It is kept by the
 * name the view's entry gives it, which an entry put in its place with its state takes along, as
 * the document's link does once read (`use-landing.ts`), and another view's there does not.
 */

import { createContext, useContext, useLayoutEffect, useRef, useState } from 'react';
import { useLocation, useMatches, useRouter, type ParsedLocation, type RouterHistory } from '@tanstack/react-router';
import { OVER_HOME, putHomeUnder } from '@/hooks/use-phone-home';
import { ShownProjectContext } from '@/hooks/use-project-address';
import { pathWithin } from '@/lib/project-paths';
import { hashOf, screenOf } from '@/lib/screens';

/** `timeline` is a draft's Chat, the definition chat in the timeline's place. */
export type PhoneTab = 'timeline' | 'chat' | 'plan' | 'documents' | 'draft';

/** An open project's tabs and a draft's, in their order. */
export const PROJECT_TABS: readonly PhoneTab[] = ['timeline', 'chat', 'plan', 'documents'];
export const DRAFT_TABS: readonly PhoneTab[] = ['timeline', 'draft', 'documents'];

declare module '@tanstack/react-router' {
  interface HistoryState {
    /** The phone's tab at the entry, none for the Timeline; at a view's, the tab under the views. */
    phoneTab?: Exclude<PhoneTab, 'timeline'>;
    /** The entry was pushed over its address's Timeline, which Back shows. */
    overTimeline?: boolean;
    /** At a view's entry, the views at it by their paths within the project, bottom to top, its own last. */
    phoneViews?: string[];
    /** At a view's entry, the view's own name, the key of the entry it opened at: its scroll is kept by it. */
    phoneView?: string;
  }
}

/** A view on the phone, as the views the project's screen shows give it to what it shows. */
export interface PhoneView {
  /** Takes it off, showing what lay under it. */
  back: () => void;
  /** The path within the project of the view under it, none where it lies on a tab. */
  under: string | null;
  /** Its scroll as it was left, 0 for a view not shown before. */
  scroll: number;
  /** Keeps its scroll as it scrolls. */
  keep: (top: number) => void;
}

/** The view showing on a phone; none off one. */
export const PhoneViewContext = createContext<PhoneView | null>(null);

interface PhoneScreen {
  tab: PhoneTab;
  /** Shows the tab, the views over it taken off first. */
  show: (tab: PhoneTab) => void;
  /** Shows the home, from the head's arrow on any tab. */
  home: () => void;
  /** The views showing, bottom to top, by their paths within the project. */
  views: readonly string[];
  /** Takes the view on top off. */
  back: () => void;
  /** The view on top's scroll as it was left, and its keep. */
  scroll: number;
  keep: (top: number) => void;
  /**
   * An address followed on the screen shows at the entry it was pushed at, to go back to the
   * Timeline's entry: what it lands on waits until it has taken that entry's place, and lands there.
   */
  following: boolean;
}

/** Each view's scroll, by its name (`phoneView`). */
const scrolls = new Map<string, number>();

/**
 * The index in the browser's history of the entry this page loaded at, the router's 0 for a new
 * one: an entry under it is an earlier page's, and the way back to it loads the page afresh.
 */
const LOADED_AT: number = (window.history.state as { __TSR_index?: number } | null)?.__TSR_index ?? 0;

/** What an entry shows on a phone: the tab under the views, and the views. */
interface Shown {
  location: ParsedLocation;
  /** Whether a view shows at it; null while a read says whether one does. */
  overlaid: boolean | null;
  /** The tab as the entry keeps it, none for the Timeline. */
  kept: Exclude<PhoneTab, 'timeline'> | undefined;
  views: string[];
  /**
   * An entry that does not say so yet: a view's pushed over the entry before it, or the Timeline's
   * followed to from it, or either reached cold.
   */
  unsaid: 'pushed' | 'followed' | 'cold' | null;
  /** The entries over the Timeline's up to it, the Timeline's own none: its tab's, and its views'. */
  over: number;
}

/** What the entry at `location` shows, `below` the entry the screen showed before it. */
export function shownAt(location: ParsedLocation, overlaid: boolean | null, below: Shown | null): Shown {
  const { state } = location;
  const shown = { location, overlaid, kept: state.phoneTab, unsaid: null };
  const pushed = below !== null && below.location.state.__TSR_index === state.__TSR_index - 1;
  if (overlaid === null) return { ...shown, views: [], over: 0 };
  if (!overlaid) {
    if (state.overTimeline === true || state.overHome === true) return { ...shown, views: [], over: state.overTimeline === true ? 1 : 0 };
    // The Timeline's, which keeps no tab: a view's entry a reload left without its view among them.
    return { ...shown, kept: undefined, views: [], unsaid: pushed ? 'followed' : 'cold', over: pushed ? below.over + 1 : 0 };
  }
  // An entry that keeps its views by their addresses reads as their paths.
  if (state.phoneViews !== undefined) {
    const views = state.phoneViews.map(pathWithin);
    return { ...shown, views, over: views.length + (state.phoneTab === undefined ? 0 : 1) };
  }
  if (pushed) return { ...shown, kept: below.kept, views: [...below.views, pathWithin(location.pathname)], unsaid: 'pushed', over: below.over + 1 };
  return { ...shown, kept: undefined, views: [pathWithin(location.pathname)], unsaid: 'cold', over: 1 };
}

/** The tab shown where an entry keeps `kept`: one the project has not, a draft's Draft past Create, shows the Timeline. */
export const tabKept = (kept: PhoneTab | undefined, draft: boolean): PhoneTab =>
  kept !== undefined && (draft ? DRAFT_TABS : PROJECT_TABS).includes(kept) ? kept : 'timeline';

/** The entry the screen shows, and the one it showed before. */
interface Screen {
  shown: Shown;
  below: Shown | null;
}

/**
 * The screen at `location`, or `screen` as it was: the router takes a new location before it draws
 * its matches, which `overlaid` tells of, and until it has, `settled`, the screen stays as it was.
 */
function screenAt(screen: Screen | null, location: ParsedLocation, overlaid: boolean | null, settled: boolean): Screen {
  if (screen === null || (settled && (screen.shown.location.state.__TSR_key !== location.state.__TSR_key || screen.shown.overlaid !== overlaid))) {
    const below = screen === null ? null : screen.shown.location.state.__TSR_key === location.state.__TSR_key ? screen.below : screen.shown;
    return { shown: shownAt(location, overlaid, below), below };
  }
  return screen;
}

/**
 * Shows `to` where `tab` shows with no view over it: the Timeline's entry, under the tab's, or the
 * Timeline's own in place; a tab's entry pushed over the Timeline's; one tab's in place of another's.
 */
function switchTab(history: RouterHistory, tab: PhoneTab, to: PhoneTab) {
  if (to === tab) return;
  const { href, state } = history.location;
  if (to === 'timeline') {
    if (state.overTimeline === true) history.back();
    else history.replace(href, { overHome: state.overHome });
  } else if (tab === 'timeline') {
    history.push(href, { phoneTab: to, overTimeline: true });
  } else {
    history.replace(href, { phoneTab: to, overTimeline: state.overTimeline });
  }
}

/**
 * The tab of the shown project's screen and the views over it, a draft's if `draft`, a view showing
 * if `overlaid`, null while the project's route reads whether its address opens one; a new
 * project's screen, outside the project's route, shows no view.
 */
export function usePhoneTab(draft: boolean, overlaid: boolean | null): PhoneScreen {
  const project = useContext(ShownProjectContext);
  const router = useRouter();
  const location = useLocation();
  const matched = useMatches({ select: (matches) => matches.at(-1)?.pathname });
  const [screen, setScreen] = useState<Screen | null>(null);
  const settled = location.pathname === matched;
  const current = screenAt(screen, location, overlaid, settled);
  if (current !== screen) setScreen(current);
  const { shown } = current;
  const { kept, views } = shown;
  const tab = tabKept(kept, draft);

  // The tab to show once Back has taken the views off.
  const afterViews = useRef<PhoneTab | null>(null);
  // An address followed on the screen while the way back to the Timeline's entry lands: its href,
  // the index of its entry and the Timeline's.
  const followed = useRef<{ href: string; from: number; to: number } | null>(null);
  const show = (to: PhoneTab) => {
    const { history } = router;
    // Where the address followed goes, it lands, and shows its tab there.
    if (followed.current !== null) return;
    if (views.length > 0) {
      afterViews.current = to;
      history.go(-views.length);
      return;
    }
    switchTab(history, tab, to);
  };

  // The entry a view's address opened at says it is one, once, and an address that opens no view,
  // the Timeline's, once the route has read whether it is a card's: followed on the screen, it goes
  // back to the Timeline's entry and takes its place there, else it has the home's put under it.
  const said = useRef<string | undefined>(undefined);
  useLayoutEffect(() => {
    if (!settled) return;
    const { history } = router;
    const { state } = shown.location;
    const key = state.__TSR_key;
    const index = state.__TSR_index;
    const following = followed.current;
    if (following !== null) {
      // Its entry, the bar's link in its place among them, shows until the way back lands.
      if (index === following.from) return;
      followed.current = null;
      if (index === following.to) {
        history.replace(following.href, { overHome: state.overHome });
        return;
      }
    }
    if (views.length === 0 && afterViews.current !== null) {
      const to = afterViews.current;
      afterViews.current = null;
      show(to);
    }
    // An entry of Chat's, its address over the project's path, is Chat's own (chat-screen.tsx).
    if (shown.unsaid === null || said.current === key || history.location.state.__TSR_key !== key || screenOf(hashOf(shown.location.href)) === 'chat') return;
    said.current = key;
    const href = history.location.href;
    if (shown.unsaid === 'followed' && index - shown.over >= LOADED_AT) {
      followed.current = { href, from: index, to: index - shown.over };
      history.go(-shown.over);
      return;
    }
    if (shown.overlaid === false) {
      putHomeUnder(history, [{ href, state: OVER_HOME }]);
      return;
    }
    const own = { phoneTab: kept, phoneViews: views, phoneView: key };
    if (shown.unsaid === 'pushed') {
      history.replace(href, own);
      return;
    }
    // A view's address is the project route's, which shows its project.
    const timeline = router.buildLocation({ to: '/projects/$address', params: { address: project!.address } }).href;
    putHomeUnder(history, [
      { href: timeline, state: OVER_HOME },
      { href, state: own },
    ]);
  });

  // Until its entry says so, a view's name is its entry's key: the history keys every one, the page's first included.
  const name = shown.location.state.phoneView ?? shown.location.state.__TSR_key!;
  const following = shown.unsaid === 'followed' && shown.location.state.__TSR_index - shown.over >= LOADED_AT;
  return {
    tab,
    show,
    // Under a tab other than the Timeline lies the Timeline's entry.
    home: () => router.history.go(kept === undefined ? -1 : -2),
    views,
    back: () => router.history.back(),
    scroll: scrolls.get(name) ?? 0,
    keep: (top) => void scrolls.set(name, top),
    following,
  };
}
