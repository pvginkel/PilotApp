/**
 * The repository's React libraries that a project takes, each by a `file:` path in its package.json, as they
 * stand. pnpm copies one into node_modules, and a file of it that was replaced, added or removed since is so
 * in the copy only after the next install.
 *
 * A project runs `bringLibraries` before each of its scripts that builds, checks, tests or serves, and what
 * goes past the scripts and starts Vite on an old copy is stopped by the plugin `librariesAsTheyStand`. This
 * module is itself read from the copy that it replaces, so a project has a file of its own that installs where
 * there is no copy yet, or one without it. It is JavaScript, typed by libraries.d.ts, since it runs in Node,
 * which loads no TypeScript of a package.
 */

/** @import * as Libraries from './libraries.js' */

import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, globSync, readFileSync, statSync } from 'node:fs';
import { join, resolve } from 'node:path';

const INSTALL = ['install', '--frozen-lockfile', '--config.confirmModulesPurge=false'];

/**
 * @typedef {object} Manifest
 * @property {Record<string, string>} [dependencies]
 * @property {Record<string, string>} [devDependencies]
 * @property {string[]} [files]
 */

/** @type {(folder: string) => Manifest} */
const manifestOf = (folder) => JSON.parse(readFileSync(join(folder, 'package.json'), 'utf8'));

/** @type {typeof Libraries.librariesOf} */
export function librariesOf(project) {
  const { dependencies, devDependencies } = manifestOf(project);
  return Object.entries({ ...dependencies, ...devDependencies })
    .filter(([, from]) => from.startsWith('file:'))
    .map(([name, from]) => ({
      name,
      folder: resolve(project, from.slice('file:'.length)),
      copy: join(project, 'node_modules', name),
    }));
}

/**
 * A hash of what a project gets of a library in a folder: its package.json, and what the `files` in it names.
 *
 * @param {string} folder
 */
function contentOf(folder) {
  const { files = [] } = manifestOf(folder);
  const taken = files.filter((name) => !name.startsWith('!'));
  const given = globSync(taken.flatMap((name) => [name, `${name}/**`]), {
    cwd: folder,
    exclude: files.filter((name) => name.startsWith('!')).map((name) => name.slice(1)),
  });
  const hash = createHash('sha256');
  for (const file of ['package.json', ...given.sort()]) {
    if (statSync(join(folder, file)).isFile()) hash.update(`${file}\0`).update(readFileSync(join(folder, file))).update('\0');
  }
  return hash.digest('hex');
}

/**
 * The libraries whose copy is an old one, or not there at all.
 *
 * @param {string} project
 */
const outdated = (project) => librariesOf(project).filter(({ folder, copy }) => !existsSync(copy) || contentOf(copy) !== contentOf(folder));

/** @param {Libraries.Library[]} libraries */
const named = (libraries) => libraries.map(({ name }) => name).join(', ');

/** @type {typeof Libraries.bringLibraries} */
export function bringLibraries(project) {
  const old = outdated(project);
  if (old.length === 0) return;
  console.log(`Installing again, for the library as it stands now: ${named(old)}`);
  execFileSync('pnpm', INSTALL, { cwd: project, stdio: 'inherit' });
}

/** @type {typeof Libraries.librariesAsTheyStand} */
export function librariesAsTheyStand(project) {
  const libraries = librariesOf(project);
  return {
    name: `libraries-${libraries.map(({ folder }) => contentOf(folder).slice(0, 12)).join('-')}`,
    config(_config, { isPreview }) {
      // A preview serves what was built, and reads no library.
      if (isPreview) return;
      const old = outdated(project);
      if (old.length > 0) {
        throw new Error(
          `${named(old)} in node_modules is not the library as it stands now. ` +
            `Run in ${project}: cexec modern-app pnpm ${INSTALL.join(' ')}`,
        );
      }
      return {
        optimizeDeps: {
          exclude: libraries.map(({ name }) => name),
          include: libraries.flatMap(({ name, folder }) => Object.keys(manifestOf(folder).dependencies ?? {}).map((each) => `${name} > ${each}`)),
        },
      };
    },
  };
}
