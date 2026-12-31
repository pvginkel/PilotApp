/**
 * The apps that the page shows, by the file that has them (other-apps/apps.json), which is built into it. All that
 * the page knows of an app stands there: it draws its own parts with no app running, and has no code about one.
 */

import type { AppRoutes } from 'pilot-core-frame';
import list from '../../other-apps/apps.json';

/** A part of an app that the navigation leads to. */
export interface Entry {
  title: string;
  /** Its first address, which the addresses in it begin with. */
  address: string;
  /** Whether a phone's navigation has it. */
  phone: boolean;
  /** The badge that stands at it as a dot: by which entry Core has it, and what a screen reader says of the dot. */
  badge?: { entry: string; says: string };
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

const isIn = (path: string, { address }: { address: string }): boolean => path === address || path.startsWith(`${address}/`);

/** The app whose address a path is; none where it is no app's. */
export const appAt = (path: string, apps: ListedApp[] = APPS): ListedApp | undefined => apps.find((app) => isIn(path, app));

/** The entry that a path is in, the innermost where one is in another; none where it is in none. */
export function entryAt(path: string, entries: Entry[] = ENTRIES): Entry | undefined {
  const around = entries.filter((entry) => isIn(path, entry));
  return around.sort((one, other) => other.address.length - one.address.length)[0];
}
