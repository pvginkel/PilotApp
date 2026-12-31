/**
 * Where the person was last in each entry of the navigation, to which a press on it leads back: the whole address,
 * and no note. The browser's tab keeps it, through a reload too, and each tab has its own.
 */

import { browserHistory, placeNow } from '@/lib/address';
import { entryAt, type Entry } from '@/lib/apps';

const STORAGE_KEY = 'pilot.shell.places';

/** The addresses, by those of the entries that they are in. */
const kept = () => JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? '{}') as Record<string, string>;

function keep(): void {
  const { href } = placeNow();
  const entry = entryAt(href);
  if (entry !== undefined) sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ ...kept(), [entry.address]: href }));
}

keep();
browserHistory.subscribe(keep);

/** The address at which the person was in the entry last, or the entry's own where they were in it nowhere. */
export const lastPlaceIn = ({ address }: Entry): string => kept()[address] ?? address;
