import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

/**
 * The file with the list of the apps that the page is built with and its server goes by: in test mode the tests' own,
 * which the tests' Core has too. Nothing else gives it another than other-apps/apps.json.
 */
export const appsList = (): string =>
  resolve(__dirname, process.env.VITE_TEST_MODE === 'true' ? 'tests/tiny-app/apps.json' : 'other-apps/apps.json')

/** Each address of an app's whose pages stand outside the shell, in tabs of their own. */
export function addressesOutside(): string[] {
  const apps = JSON.parse(readFileSync(appsList(), 'utf8')) as { outside?: string[] }[]
  return apps.flatMap(({ outside = [] }) => outside)
}
