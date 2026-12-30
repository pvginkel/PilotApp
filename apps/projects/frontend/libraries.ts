import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, globSync, readFileSync, statSync } from 'node:fs'
import { join, resolve } from 'node:path'
import type { Plugin } from 'vite'

/**
 * The repository's libraries that a frontend takes, each by a `file:` path in its package.json, as they
 * stand. pnpm copies one into node_modules, and a file of it that was replaced, added or removed since is
 * so in the copy only after the next install. package.json runs this file before each script that builds,
 * checks, tests or serves, and it installs again where a copy is an old one. What goes past the scripts
 * and starts Vite on an old one is stopped by the plugin below.
 */

const INSTALL = ['install', '--frozen-lockfile', '--config.confirmModulesPurge=false']

interface Library {
  name: string
  /** Where it stands in the repository. */
  folder: string
  /** Where it is installed. */
  copy: string
}

interface Manifest {
  dependencies?: Record<string, string>
  devDependencies?: Record<string, string>
  files?: string[]
}

const manifestOf = (folder: string): Manifest => JSON.parse(readFileSync(join(folder, 'package.json'), 'utf8'))

export function librariesOf(frontend: string): Library[] {
  const { dependencies, devDependencies } = manifestOf(frontend)
  return Object.entries({ ...dependencies, ...devDependencies })
    .filter(([, from]) => from.startsWith('file:'))
    .map(([name, from]) => ({
      name,
      folder: resolve(frontend, from.slice('file:'.length)),
      copy: join(frontend, 'node_modules', name),
    }))
}

/** A hash of what an app gets of a library in a folder: its package.json, and what the `files` in it names. */
function contentOf(folder: string): string {
  const { files = [] } = manifestOf(folder)
  const taken = files.filter((name) => !name.startsWith('!'))
  const given = globSync(taken.flatMap((name) => [name, `${name}/**`]), {
    cwd: folder,
    exclude: files.filter((name) => name.startsWith('!')).map((name) => name.slice(1)),
  })
  const hash = createHash('sha256')
  for (const file of ['package.json', ...given.sort()]) {
    if (statSync(join(folder, file)).isFile()) hash.update(`${file}\0`).update(readFileSync(join(folder, file))).update('\0')
  }
  return hash.digest('hex')
}

/** The libraries whose copy is an old one, or not there at all. */
const outdated = (frontend: string): Library[] =>
  librariesOf(frontend).filter(({ folder, copy }) => !existsSync(copy) || contentOf(copy) !== contentOf(folder))

const named = (libraries: Library[]): string => libraries.map(({ name }) => name).join(', ')

/** Installs a frontend again where a library is no longer what its copy is. */
export function bringLibraries(frontend: string): void {
  const old = outdated(frontend)
  if (old.length === 0) return
  console.log(`Installing again, for the library as it stands now: ${named(old)}`)
  execFileSync('pnpm', INSTALL, { cwd: frontend, stdio: 'inherit' })
}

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
export function librariesAsTheyStand(frontend: string): Plugin {
  const libraries = librariesOf(frontend)
  return {
    name: `libraries-${libraries.map(({ folder }) => contentOf(folder).slice(0, 12)).join('-')}`,
    config(_config, { isPreview }) {
      // A preview serves what was built, and reads no library.
      if (isPreview) return
      const old = outdated(frontend)
      if (old.length > 0) {
        throw new Error(
          `${named(old)} in node_modules is not the library as it stands now. ` +
            `Run in ${frontend}: cexec modern-app pnpm ${INSTALL.join(' ')}`
        )
      }
      return {
        optimizeDeps: {
          exclude: libraries.map(({ name }) => name),
          include: libraries.flatMap(({ name, folder }) =>
            Object.keys(manifestOf(folder).dependencies ?? {}).map((each) => `${name} > ${each}`)
          ),
        },
      }
    },
  }
}

if (import.meta.main) bringLibraries(import.meta.dirname)
