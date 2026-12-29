import type { ProxyOptions } from 'vite'

/**
 * App-owned proxy extensions — merged into the Vite dev server and preview proxy config.
 * Modify this file to add app-specific proxy entries (e.g. iframe targets, external APIs).
 * This file is never overwritten by template updates.
 */
export function loadAppProxies(): Record<string, ProxyOptions> {
  return {
    // The environments' editors, their WebSockets with them, from the editors' proxy (codeproxy/):
    // the dev stack's, or a Playwright worker's own (tests/support/app-services-extensions.ts). It
    // gets the browser's own Host, as from nginx.
    '/code/': { target: process.env.CODE_PROXY_URL || 'http://localhost:3504', ws: true },
    // Core's API, from the backend of Core's beside the app's own, with the browser's own Host too:
    // Core makes of it the address that a sign-in comes back to.
    '/api/core/': { target: process.env.CORE_URL || 'http://localhost:3521' },
  }
}
