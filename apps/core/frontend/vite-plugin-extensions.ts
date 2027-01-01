import { text } from 'node:stream/consumers'
import type { Connect, Plugin, PluginOption } from 'vite'
import { librariesAsTheyStand } from 'pilot-ui/libraries'
import { appsList, buildFolder } from './vite-apps-list'
import { buildCommit } from './vite-build-commit'
import { serviceWorker } from './vite-service-worker'

const IN_TEST_MODE = () => process.env.VITE_TEST_MODE === 'true'

/**
 * In test mode the page has the list of the tests' apps in the place of its own (src/lib/apps.ts), unless the settings
 * ask for its own (vite-apps-list.ts). By them a build goes into one folder or the other, and a preview serves it from there.
 */
const testsApps: Plugin = {
  name: 'tests-apps',
  enforce: 'pre',
  apply: IN_TEST_MODE,
  config: () => ({ build: { outDir: buildFolder() } }),
  resolveId: (source) => (source.endsWith('/other-apps/apps.json') ? appsList() : undefined),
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
  return [testsApps, testsVersion(), buildCommit(), serviceWorker(), librariesAsTheyStand(__dirname)]
}
