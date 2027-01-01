/**
 * Where a press on one of the app's entries in the shell's navigation leads (F160.1, F175.1), which the shell asks the
 * app for before it goes: to the screen as the person left it (`use-screens.ts`), one more entry in the browser's history
 * (F160.4, F175.2), and on a phone Chat's list over the home and back (F175.6). The address is as the bar has it, its
 * entry keeping what the app keeps there, the path behind Chat or the dashboard with it.
 */

import { useEffect } from 'react';
import { useRouter, type HistoryState } from '@tanstack/react-router';
import type { Note, Way } from 'pilot-core-frame';
import { OVER_HOME } from '@/hooks/use-phone-home';
import type { Screens } from '@/hooks/use-screens';
import { inBar } from '@/lib/app-history';
import { frame } from '@/lib/frame';
import { IN_BAR, type Screen } from '@/lib/screens';

const SCREENS: readonly Screen[] = ['projects', 'chat', 'dashboard'];

/** The way to the app's address `href`, whose entry keeps `state`: one more entry, or in the place of the one showing. */
function to(href: string, state: HistoryState, adds: boolean): Way {
  const { href: address, keeps } = inBar(href, state);
  return { href: address, note: keeps as Note, adds };
}

/**
 * The way that a press on the entry at `entry` goes, `href` where each screen is and `state` what the entry showing
 * keeps. On a phone Chat lies over the home, which Projects is the way back to; the dashboard has no entry there.
 */
export function wayBy(entry: string, phone: boolean, href: Screens['href'], state: HistoryState): Way | undefined {
  const screen = SCREENS.find((each) => IN_BAR[each] === entry);
  if (screen === undefined) return undefined;
  if (!phone) return to(href[screen], {}, true);
  if (screen === 'chat') return to(href.chat, OVER_HOME, true);
  return state.overHome === true ? 'back' : to('/', {}, false);
}

export function useEntryPresses(phone: boolean, { href }: Screens): void {
  const { history } = useRouter();
  const { projects, chat, dashboard } = href;
  useEffect(
    () => frame().onEntry((entry) => wayBy(entry, phone, { projects, chat, dashboard }, history.location.state)),
    [phone, projects, chat, dashboard, history],
  );
}
