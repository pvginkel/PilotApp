/**
 * The apps that the page shows, by the file that has them (other-apps/apps.json), which is built into it. All that
 * the page knows of an app stands there: it draws its own parts with no app running, and has no code about one.
 */

import { isUnder, type AppRoutes } from 'pilot-core-frame';
import list from '../../other-apps/apps.json';

/** A part of an app that the navigation leads to. */
export interface Entry {
  title: string;
  /** Its first address, which the addresses in it begin with. */
  address: string;
  /** Whether a phone's navigation has it. */
  phone: boolean;
  /**
   * The badge that stands at it as a dot: by which entry Core has it, what a screen reader calls the dot in the top bar,
   * and what it says of it after the entry's name on a phone.
   */
  badge?: { entry: string; dot: string; says: string };
  /** An SVG, whole, in the colour of the text around it. */
  icon: string;
}

export interface ListedApp extends AppRoutes {
  name: string;
  title: string;
  entries: Entry[];
}

export const APPS: ListedApp[] = list;

/** The whole navigation, the first of it being where the bare address leads. */
export const ENTRIES: Entry[] = APPS.flatMap(({ entries }) => entries);

/** The app whose address this is; none where it is no app's. */
export const appAt = (href: string, apps: ListedApp[] = APPS): ListedApp | undefined => apps.find(({ address }) => isUnder(address, href));

/** The entry that an address is in, the innermost where one is in another; none where it is in none. */
export function entryAt(href: string, entries: Entry[] = ENTRIES): Entry | undefined {
  const around = entries.filter(({ address }) => isUnder(address, href));
  return around.sort((one, other) => other.address.length - one.address.length)[0];
}
