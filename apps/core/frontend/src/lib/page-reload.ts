/**
 * The reload of the whole page, every app's frame with it, which is owed for one of two things alone: a newer version of
 * this page (use-newer-version.ts), and an app whose page says things of another version than this one takes
 * (pilot-core-frame's words.ts). It is done once it takes nothing from anybody (use-owed-reload.ts).
 *
 * It is done once for a version. Where the page that came then is no newer, or still doesn't fit, as in the middle of a
 * roll, another reload would bring the same again and again. So the browser's tab remembers what the last ones were for.
 */

import { told, type Told } from 'pilot-core-frame';

const STORAGE_KEY = 'pilot.shell.reloaded-for';

/** The versions for which it is owed, or was done, by the address of the page that has each: `/` is this one's. */
type Versions = Record<string, string>;

const without = (versions: Versions, page: string): Versions => Object.fromEntries(Object.entries(versions).filter(([each]) => each !== page));

interface PageReload {
  isOwed: Told<boolean>;
  /** The page at this address has another version than the one that fits. False where the reload was done for that already. */
  owe: (page: string, version: string) => boolean;
  /** It has the one that fits. */
  settle: (page: string) => void;
  reload: () => void;
}

/** `load` loads the page again. */
export function pageReloadBy(load: () => void): PageReload {
  let owed: Versions = {};
  const { tell, ...isOwed } = told(false);
  const oweFor = (versions: Versions) => {
    owed = versions;
    tell(Object.keys(owed).length > 0);
  };
  const done = () => JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? '{}') as Versions;
  const remember = (versions: Versions) => sessionStorage.setItem(STORAGE_KEY, JSON.stringify(versions));
  return {
    isOwed,
    owe: (page, version) => {
      const isDone = done()[page] === version;
      oweFor(isDone ? without(owed, page) : { ...owed, [page]: version });
      return !isDone;
    },
    settle: (page) => {
      oweFor(without(owed, page));
      remember(without(done(), page));
    },
    reload: () => {
      remember({ ...done(), ...owed });
      load();
    },
  };
}

export const pageReload = pageReloadBy(() => window.location.reload());
