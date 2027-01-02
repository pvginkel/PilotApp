import { text } from 'node:stream/consumers'
import type { Connect, Plugin, PluginOption } from 'vite'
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
 * In test mode a spec says what the page server has in the page's `version.json`, as after a roll: a PUT of it, and a
 * DELETE has there what was there before, a build's own version, and a dev server's page.
 */
function testsVersion(): Plugin {
  let said: string | undefined
  const answer: Connect.NextHandleFunction = (request, response, next) => {
    if (request.method === 'GET' && said === undefined) next()
    else if (request.method === 'GET') {
      response.setHeader('Content-Type', 'application/json')
      response.end(said)
    } else {
      void text(request).then((body) => {
        said = request.method === 'PUT' ? body : undefined
        response.statusCode = 204
        response.end()
      })
    }
  }
  const serve = ({ middlewares }: { middlewares: Connect.Server }) => void middlewares.use('/ui/projects/version.json', answer)
  return { name: 'tests-version', apply: () => process.env.VITE_TEST_MODE === 'true', configureServer: serve, configurePreviewServer: serve }
}

/**
 * App-owned plugin extensions — appended to the Vite config's plugins, in dev, build and preview.
 * Modify this file to add app-specific plugins (e.g. files served and built from outside public/).
 * This file is never overwritten by template updates.
 */
export function loadAppPlugins(): PluginOption[] {
  return [atOwnAddress, testsVersion(), buildCommit(), librariesAsTheyStand(__dirname)]
}
