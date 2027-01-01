import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const inTestMode = () => process.env.VITE_TEST_MODE === 'true'

/**
 * Whether the page is one in test mode with its own list of the apps, for the browser suite of an app of Pilot's, which
 * has that app in the real page's frame. Outside test mode the setting means nothing.
 */
const withOwnApps = () => inTestMode() && process.env.TEST_MODE_APPS === 'own'

/**
 * The file with the list of the apps that the page is built with and its server goes by. In test mode it is that of
 * Core's own tests, which the tests' Core has too, unless the page is one withOwnApps. Nothing else gives it another
 * than other-apps/apps.json.
 */
export const appsList = (): string => resolve(__dirname, inTestMode() && !withOwnApps() ? 'tests/tiny-app/apps.json' : 'other-apps/apps.json')

/** The folder of the build: one withOwnApps has its own beside dist/, which Core's own suite is served from. */
export const buildFolder = (): string => resolve(__dirname, withOwnApps() ? 'node_modules/.tmp/own-apps' : 'dist')

/** Each address of an app's whose pages stand outside the shell, in tabs of their own. */
export function addressesOutside(): string[] {
  const apps = JSON.parse(readFileSync(appsList(), 'utf8')) as { outside?: string[] }[]
  return apps.flatMap(({ outside = [] }) => outside)
}
