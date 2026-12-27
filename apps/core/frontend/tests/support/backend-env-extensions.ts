/**
 * App-owned environment extensions — merged over the environment of each backend the Playwright
 * workers start (tests/support/process/servers.ts), after the template's own.
 * Modify this file to give the suite's backends app-specific settings.
 * This file is never overwritten by template updates.
 */

type LoadAppBackendEnv = (backendUrl: string, frontendUrl: string) => NodeJS.ProcessEnv;

/** The settings of the backend serving at `backendUrl` the frontend at `frontendUrl`. */
export const loadAppBackendEnv: LoadAppBackendEnv = () => ({});
