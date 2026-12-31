import type { ProxyOptions } from 'vite'

/**
 * App-owned proxy extensions — merged into the Vite dev server and preview proxy config.
 * Modify this file to add app-specific proxy entries (e.g. iframe targets, external APIs).
 * This file is never overwritten by template updates.
 *
 * The apps' own pages and their APIs are where APPS_URL says, as a page server passes them on. Without it there are none.
 */
export function loadAppProxies(): Record<string, ProxyOptions> {
  const target = process.env.APPS_URL
  return target ? { '/ui/': { target }, '^/api/(?!core/)': { target } } : {}
}
