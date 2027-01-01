/**
 * What the tiny app does with the browser's history, by the calls and in the order of today's app
 * (apps/projects/frontend/src/hooks/use-phone-home.ts and use-phone-tab.ts, src/components/shell/home-tabs.tsx). On a
 * phone its home lies under the list of its ships, and that under a ship, by a note at each entry; one that has none,
 * as a link's from elsewhere, gets what is missing put under it. A press on an entry of the navigation goes by the
 * notes there too. An old address of one of its charts takes its new form in place.
 */

import { useEffect, useLayoutEffect, useRef, useSyncExternalStore } from 'react';
import type { HistoryState } from '@tanstack/react-router';
import type { Frame } from 'pilot-core-frame';
import { isPhone, usePhone } from 'pilot-ui';

declare module '@tanstack/react-router' {
  interface HistoryState {
    /** On a phone, the entry lies on the home's. */
    overHome?: boolean;
    /** On a phone, the entry lies on the list's. */
    overList?: boolean;
    /** How many entries lie under it up to the one that the app was come to at. */
    over?: number;
    /** A picker is open over the page, at the same address. */
    picker?: boolean;
    /** The tab that shows. */
    tab?: string;
    /** A long log, to show that a note is kept whole. */
    log?: string[];
  }
}

/** Some 200 kB, with letters of more than a byte. */
export const LOG = Array.from({ length: 5000 }, (_, line) => `Line ${line} of the harbour’s log: a boat from Tromsø`);

export function useShipsHistory(name: string, { history, arrival, shown, onEntry }: Frame) {
  const home = `/${name}`;
  const list = `${home}/ships`;
  const phone = usePhone();
  const isShown = useSyncExternalStore(shown.onChange, shown.read);
  const { href, pathname, state } = useSyncExternalStore(history.subscribe, () => history.location);

  useLayoutEffect(() => {
    if (!phone || !isShown || pathname === home || state.overHome === true || state.overList === true || arrival() === 'typed') return;
    history.replace(home, {});
    if (pathname.startsWith(`${list}/`)) {
      history.push(list, { overHome: true });
      history.push(href, { ...state, overList: true });
    } else history.push(href, { ...state, overHome: true });
  });

  const [, chart] = /#chart\/(\w+)$/.exec(href) ?? [];
  useLayoutEffect(() => {
    if (chart !== undefined) history.replace(`${home}/charts/${chart}`, {});
  }, [home, chart, history]);

  useEffect(
    () =>
      onEntry((entry) => {
        if (!isPhone()) return undefined;
        if (entry === list) return { href: list, note: { overHome: true }, adds: true };
        return history.location.state.overHome === true ? 'back' : { href: home, note: {}, adds: false };
      }),
    [home, list, history, onEntry],
  );

  // An address to put in the place of the entry that the app was come to at, once the way back there has led to it.
  const instead = useRef<{ href: string; index: number }>(null);
  useLayoutEffect(() => {
    if (instead.current?.index !== state.__TSR_index) return;
    history.replace(instead.current.href, { tab: 'instead' });
    instead.current = null;
  });

  const under = state.over ?? 0;
  return {
    /** What an entry over this one says. */
    next: (note: HistoryState): HistoryState => ({ ...note, over: under + 1 }),
    openPicker: () => history.push(href, { ...state, picker: true, over: under + 1 }),
    keepTab: () => history.replace(href, { ...state, tab: 'log' }),
    openLog: () => history.push(`${home}/log`, { log: LOG }),
    /** From an entry over the one that the app was come to at. */
    goInstead: (href: string) => {
      instead.current = { href, index: state.__TSR_index - under };
      history.go(-under);
    },
  };
}
