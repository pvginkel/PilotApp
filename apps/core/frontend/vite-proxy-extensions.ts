import type { ProxyOptions } from 'vite'
import { addressesOutside } from './vite-apps-list'

/**
 * App-owned proxy extensions — merged into the Vite dev server and preview proxy config.
 * Modify this file to add app-specific proxy entries (e.g. iframe targets, external APIs).
 * This file is never overwritten by template updates.
 *
 * The apps' own pages, those that stand outside the shell and their APIs are where APPS_URL says, as a page server passes
 * them on. Without it there are none.
 */
export function loadAppProxies(): Record<string, ProxyOptions> {
  const target = process.env.APPS_URL
  if (!target) return {}
  const addresses = ['/ui/', '^/api/(?!core/)', ...addressesOutside()]
  return Object.fromEntries(addresses.map((address) => [address, { target }]))
}
