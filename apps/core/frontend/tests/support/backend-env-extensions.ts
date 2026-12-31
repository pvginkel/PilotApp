/**
 * App-owned environment extensions — merged over the environment of each backend the Playwright
 * workers start (tests/support/process/servers.ts), after the template's own.
 * Modify this file to give the suite's backends app-specific settings.
 * This file is never overwritten by template updates.
 */

import { HARBOUR_CLIENT_ID, TINY_LIST } from './tiny-app';

/**
 * The settings of the backend serving at `backendUrl` the frontend at `frontendUrl`: a Core with its sign-in on,
 * which signs people in by the Keycloak that it serves itself (apps/core/backend/app/services/fake_keycloak.py).
 * The browser goes to that one's form at Core's own port.
 */
export function loadAppBackendEnv(backendUrl: string, frontendUrl: string): NodeJS.ProcessEnv {
  return {
    BASEURL: frontendUrl,
    OIDC_ENABLED: 'true',
    OIDC_ISSUER_URL: `${backendUrl}/api/core/testing/keycloak`,
    // Invented: Core and the Keycloak it serves both take them from here.
    OIDC_CLIENT_ID: 'pilot-app',
    OIDC_CLIENT_SECRET: 'playwright-core-secret',
    // The suite's pages are served over plain HTTP.
    OIDC_COOKIE_SECURE: 'false',
    // Its script's: the apps that it knows, which the shell has too.
    TESTING_APPS_LIST: TINY_LIST,
    HARBOUR_CLIENT_ID,
  };
}
