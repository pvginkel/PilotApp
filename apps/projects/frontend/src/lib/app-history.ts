/**
 * The history of the app's router, which has each address in the app's own form (`screens.ts`), over the history of the
 * address bar, which has it in the bar's:
 *
 * | The app's | In the bar |
 * |---|---|
 * | `/`, the home | `/projects` |
 * | `/projects/<project>/…` | the same |
 * | `<path>#chat/`, `<path>#chat/<id>` | `/projects/chat`, `/projects/chat/<id>` |
 * | `<path>#dash`, `<path>#dash/<tab>/<state>` | `/projects/dashboard`, `/projects/dashboard#<tab>/<state>` |
 *
 * The path behind Chat or the dashboard isn't in the bar, so the browser's entry keeps it. Where an entry has none, as
 * one that a link led to, it is the last that the page had, and the home's in a page that has had none.
 *
 * An entry in any other form gives way to the bar's in its place, before the app hears of it: the app's own form, which
 * links to Pilot had once and a person can still type, also behind a path of the bar's. That the address was typed is
 * kept with the entry, as `typed` of its state, until the app writes there or the page is loaded at it.
 */

import { createMemoryHistory, type HistoryState, type RouterHistory } from '@tanstack/react-router';
import { CHAT, DASH, hashOf, IN_BAR, pathBehind, screenInBar, screenOf } from '@/lib/screens';

declare module '@tanstack/react-router' {
  interface HistoryState {
    /** At an entry of Chat's or the dashboard's: its address was typed into the open page, and nothing has been written there since. */
    typed?: boolean;
  }
}

type Location = RouterHistory['location'];

/** The state of an entry of the bar's: the app's, with the path behind Chat or the dashboard, of which the app doesn't hear. */
type Kept = Location['state'] & { behind?: string };

const HOME = '/';

/** The bar's address for `href`, one of the app's. */
function toBar(href: string): string {
  const hash = hashOf(href);
  switch (screenOf(hash)) {
    case 'chat':
      return hash === CHAT ? IN_BAR.chat : `${IN_BAR.chat}/${hash.slice(CHAT.length)}`;
    case 'dashboard': {
      const named = hash.slice(DASH.length + 1);
      return named === '' ? IN_BAR.dashboard : `${IN_BAR.dashboard}#${named}`;
    }
    case 'projects':
      return href.replace(/^\/(?=$|[?#])/, IN_BAR.projects);
  }
}

/** The app's address for `href`, one of the bar's in any form, with the path `behind` under Chat and the dashboard. */
function fromBar(href: string, behind: string): string {
  const hash = hashOf(href);
  const path = pathBehind(href).replace(/\?.*$/, '');
  const screen = screenInBar(path);
  if (screen === 'projects') return href.replace(/^\/projects\/?(?=$|[?#])/, HOME);
  // The app's own form, typed while the bar was at another.
  if (screenOf(hash) !== 'projects') return behind + hash;
  if (screen === 'chat') return `${behind}${CHAT}${path.slice(IN_BAR.chat.length + 1)}`;
  return behind + (hash === '' ? DASH : `${DASH}/${hash.slice(1)}`);
}

/** An address in its parts, by the router's own way to read one. */
function locationOf(href: string, state: Location['state']): Location {
  const { location } = createMemoryHistory({ initialEntries: [href] });
  return { ...location, state };
}

/** What the bar's entry keeps of the app's `state` at its address `href`. */
function kept(href: string, state: HistoryState | undefined): Partial<Kept> {
  const keeps: Partial<Kept> = { ...state };
  delete keeps.typed;
  if (screenOf(hashOf(href)) !== 'projects') keeps.behind = pathBehind(href);
  return keeps;
}

/** The app's history over the `bar`'s; `typedIn` whether the address that the bar is at was typed into the open page. */
export function appHistory(bar: RouterHistory, typedIn: () => boolean): RouterHistory {
  let last = HOME;

  /** The entry showing: where the bar has it, what it keeps, and where the app is at it. */
  const entry = () => {
    const { href, state } = bar.location;
    const { behind, ...own }: Kept = state;
    return { href, own, hasBehind: behind !== undefined, inside: fromBar(href, behind ?? last) };
  };
  /** Gives the entry showing the bar's form, and all that it is to keep, as the page `loads` at it or comes to it. */
  const settle = (loads: boolean): void => {
    const { href, own, hasBehind, inside } = entry();
    const over = screenOf(hashOf(inside)) !== 'projects';
    if (toBar(inside) === href && (hasBehind || !over) && !(loads && own.typed)) return;
    const typed = over && (typedIn() || (own.typed === true && !loads));
    bar.replace(toBar(inside), { ...kept(inside, own), ...(typed && { typed }) });
  };
  const read = (): Location => {
    const { own, inside } = entry();
    last = pathBehind(inside);
    return locationOf(inside, own);
  };

  settle(true);
  let location = read();
  const subscribers: RouterHistory['subscribers'] = new Set();
  const notify: RouterHistory['notify'] = (action) => subscribers.forEach((subscriber) => subscriber({ location, action }));
  let settling = false;
  bar.subscribe(({ action }) => {
    if (settling) return;
    settling = true;
    settle(false);
    settling = false;
    location = read();
    notify(action);
  });

  return {
    ...bar,
    get location() {
      return location;
    },
    get length() {
      return bar.length;
    },
    subscribers,
    notify,
    subscribe: (subscriber) => {
      subscribers.add(subscriber);
      return () => void subscribers.delete(subscriber);
    },
    push: (href, state, options) => bar.push(toBar(href), kept(href, state), options),
    replace: (href, state, options) => bar.replace(toBar(href), kept(href, state), options),
    createHref: (href) => bar.createHref(toBar(href)),
  };
}
