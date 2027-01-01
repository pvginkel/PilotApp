/**
 * Where the person was last in each entry of the navigation, to which a press on it leads back: the whole address,
 * and no note. The browser's tab keeps it, through a reload too, and each tab has its own.
 *
 * An address that the page is led to, as by a link, is what somebody asked for, and its app can know a newer form of it,
 * which can be in another entry. So where the first that the app writes there takes the address's place, the person was
 * never at that one, and its entry leads to where they were before. What the app writes itself is a place as any other.
 */

import { browserHistory, placeNow } from '@/lib/address';
import { entryAt, type Entry } from '@/lib/apps';

const STORAGE_KEY = 'pilot.shell.places';

/** The last two addresses in each entry, the newest first, by the entries' own: the older counts where the newer was none. */
type Places = Record<string, string[]>;

const kept = () => JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? '{}') as Places;

/** Keeps of the entry that `href` is in, where it is in one, what `change` makes of the other addresses there. */
function keep(href: string, change: (others: string[]) => string[]): void {
  const entry = entryAt(href);
  if (entry === undefined) return;
  const places = kept();
  const others = (places[entry.address] ?? []).filter((each) => each !== href);
  sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ ...places, [entry.address]: change(others) }));
}

const add = (href: string) => keep(href, (others) => [href, ...others].slice(0, 2));
const takeBack = (href: string) => keep(href, (others) => others);

let last = placeNow();
/** Whether the app wrote that one, and the page wasn't led there. */
let isApps = false;

add(last.href);
browserHistory.subscribe(() => {
  const place = placeNow();
  if (place === last) return;
  // A move in the frame has the number of the page's last.
  const byApp = place.move === last.move;
  if (byApp && !isApps && place.index === last.index) takeBack(last.href);
  add(place.href);
  last = place;
  isApps = byApp;
});

/** The address at which the person was in the entry last, or the entry's own where they were in it nowhere. */
export const lastPlaceIn = ({ address }: Entry): string => kept()[address]?.[0] ?? address;
