import { resolve } from 'node:path'
import type { Plugin, PluginOption } from 'vite'
import { librariesAsTheyStand } from 'pilot-ui/libraries'

/**
 * In test mode the page has the list of the tests' apps in the place of its own (src/lib/apps.ts), which the
 * tests' Core has too. Nothing else gives it another list than other-apps/apps.json.
 */
const testsApps: Plugin = {
  name: 'tests-apps',
  enforce: 'pre',
  apply: () => process.env.VITE_TEST_MODE === 'true',
  resolveId: (source) => (source.endsWith('/other-apps/apps.json') ? resolve(__dirname, 'tests/tiny-app/apps.json') : undefined),
}

/**
 * App-owned plugin extensions — appended to the Vite config's plugins, in dev, build and preview.
 * Modify this file to add app-specific plugins (e.g. files served and built from outside public/).
 * This file is never overwritten by template updates.
 */
export function loadAppPlugins(): PluginOption[] {
  return [testsApps, librariesAsTheyStand(__dirname)]
}
