import type { Plugin } from 'vite';

export interface Library {
  name: string;
  /** Where it stands in the repository. */
  folder: string;
  /** Where it is installed. */
  copy: string;
}

/** The libraries that the project in a folder takes. */
export function librariesOf(project: string): Library[];

/** Installs a project again where a library is no longer what its copy is. */
export function bringLibraries(project: string): void;

/**
 * Starts Vite on the libraries as they stand, or not at all, and never on one that it bundled before.
 *
 * Vite bundles a page's packages ahead, into a cache that goes by the lock file, which a change of a library
 * leaves as it is. So a library is left out of it. The packages that it brings are named, by the way that leads
 * to them: Vite leaves unbundled what only a module of node_modules imports, and serves no CommonJS one so.
 *
 * The plugin has the libraries' content in its name, since what Vite serves goes by the plugins' names too:
 * a browser may keep a module of node_modules for a year, by an address that is new only with the cache.
 */
export function librariesAsTheyStand(project: string): Plugin;
