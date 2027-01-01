import fs from 'node:fs'
import path from 'node:path'
import type { Plugin } from 'vite'
import { addressesOutside } from './vite-apps-list'

const SOURCE = path.resolve(__dirname, 'src/workers/service-worker.js')

/** The worker as a browser gets it: what it has to know of the apps, and then its source. */
const script = () => `const OUTSIDE = ${JSON.stringify(addressesOutside())};\n${fs.readFileSync(SOURCE, 'utf8')}`

/**
 * Serves the service worker as `/sw.js` from the dev server, and writes it to the build's root. An installed Pilot and a
 * device's notifications live by that address and by the scope that it gives the worker, so neither ever changes.
 */
export function serviceWorker(): Plugin {
  return {
    name: 'service-worker',
    configureServer: ({ middlewares }) => {
      middlewares.use('/sw.js', (_, response) => {
        response.setHeader('Content-Type', 'text/javascript')
        response.setHeader('Cache-Control', 'no-cache')
        response.end(script())
      })
    },
    generateBundle() {
      this.emitFile({ type: 'asset', fileName: 'sw.js', source: script() })
    },
  }
}
