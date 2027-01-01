import type { ProxyOptions } from 'vite'
import { addressesOutside } from './vite-apps-list'

/**
 * App-owned proxy extensions — merged into the Vite dev server and preview proxy config.
 * Modify this file to add app-specific proxy entries (e.g. iframe targets, external APIs).
 * This file is never overwritten by template updates.
 *
 * The apps' own pages, those that stand outside the shell and their APIs are where APPS_URL says, as a page server passes
 * them on. Without it there are none. A page's web socket goes along: that of an app's own dev server, by which a change of
 * its code shows, and an editor's.
 */
export function loadAppProxies(): Record<string, ProxyOptions> {
  const target = process.env.APPS_URL
  if (!target) return {}
  const pages = Object.fromEntries(['/ui/', ...addressesOutside()].map((address) => [address, { target, ws: true }]))
  return { ...pages, '^/api/(?!core/)': { target } }
}
