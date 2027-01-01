import { text } from 'node:stream/consumers'
import { resolve } from 'node:path'
import type { Connect, Plugin, PluginOption } from 'vite'
import { librariesAsTheyStand } from 'pilot-ui/libraries'
import { buildCommit } from './vite-build-commit'

const IN_TEST_MODE = () => process.env.VITE_TEST_MODE === 'true'

/**
 * In test mode the page has the list of the tests' apps in the place of its own (src/lib/apps.ts), which the
 * tests' Core has too. Nothing else gives it another list than other-apps/apps.json.
 */
const testsApps: Plugin = {
  name: 'tests-apps',
  enforce: 'pre',
  apply: IN_TEST_MODE,
  resolveId: (source) => (source.endsWith('/other-apps/apps.json') ? resolve(__dirname, 'tests/tiny-app/apps.json') : undefined),
}

/**
 * In test mode a spec says what the page server has in `/version.json`, as after a roll: a PUT of it, and a DELETE has
 * the page's own version there again.
 */
function testsVersion(): Plugin {
  let said: string | undefined
  const answer: Connect.NextHandleFunction = (request, response, next) => {
    if (request.method === 'GET' && said === undefined) next()
    else if (request.method === 'GET') response.end(said)
    else {
      void text(request).then((body) => {
        said = request.method === 'PUT' ? body : undefined
        response.statusCode = 204
        response.end()
      })
    }
  }
  const serve = ({ middlewares }: { middlewares: Connect.Server }) => void middlewares.use('/version.json', answer)
  return { name: 'tests-version', apply: IN_TEST_MODE, configureServer: serve, configurePreviewServer: serve }
}

/**
 * App-owned plugin extensions — appended to the Vite config's plugins, in dev, build and preview.
 * Modify this file to add app-specific plugins (e.g. files served and built from outside public/).
 * This file is never overwritten by template updates.
 */
export function loadAppPlugins(): PluginOption[] {
  return [testsApps, testsVersion(), buildCommit(), librariesAsTheyStand(__dirname)]
}
