import type { Plugin, PluginOption } from 'vite'
import { librariesAsTheyStand } from 'pilot-ui/libraries'
import { buildCommit } from './vite-build-commit'

/**
 * The page is at an address of its own, where the shell has it in a frame, and its files are under that one. The build's
 * hashed ones are in a folder that no project's address names, since those are of small letters, digits and hyphens.
 */
export const atOwnAddress: Plugin = {
  name: 'at-own-address',
  config: () => ({ base: '/ui/projects/', build: { assetsDir: '_assets' } }),
}

/**
 * App-owned plugin extensions — appended to the Vite config's plugins, in dev, build and preview.
 * Modify this file to add app-specific plugins (e.g. files served and built from outside public/).
 * This file is never overwritten by template updates.
 */
export function loadAppPlugins(): PluginOption[] {
  return [atOwnAddress, buildCommit(), librariesAsTheyStand(__dirname)]
}
