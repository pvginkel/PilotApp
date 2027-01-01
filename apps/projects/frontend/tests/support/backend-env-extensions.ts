/**
 * App-owned environment extensions — merged over the environment of each backend the Playwright
 * workers start (tests/support/process/servers.ts), after the template's own.
 * Modify this file to give the suite's backends app-specific settings.
 * This file is never overwritten by template updates.
 */

import { generateKeyPairSync } from 'node:crypto';

// Invented: the bearer the backend's client sends its own fake, which checks it.
export const FAKE_CONTROLLER_TOKEN = 'playwright-fake-controller';

// Invented: the collector's bearer, which the backend's reads of its own fake collector carry and
// the fake checks.
export const FAKE_COLLECTOR_TOKEN = 'playwright-fake-collector';

// More work items than a worker's specs start.
const UNBOUNDED_WORK = 10_000;

// Longer than a worker's specs run: the batcher places no wait's run, and a spec places it
// (tests/support/waits.ts).
const NO_BATCH_SECONDS = 86_400;

/** The settings of the backend serving at `backendUrl` the page at `frontendUrl`, the shell's address. */
export function loadAppBackendEnv(backendUrl: string, frontendUrl: string): NodeJS.ProcessEnv {
  return {
    // The stage's address, the page's origin: every link of Pilot's the backend hands out is on it,
    // and a link on it is Pilot's own, which a landing reads and the page draws as its thing.
    BASEURL: frontendUrl,
    // A local stage, whatever the run's own (CI's validation Job sets STAGE=tst): in any other the
    // backend fetches the frontend's version.json on every stream connect and sends it as the
    // page's version (backend/app/services/frontend_version_service.py), and a build under vite
    // preview serves its commit there, so that a page takes the commit, not the version a spec
    // posts, as the one it runs (tests/shell/new-version.spec.ts).
    STAGE: 'local-tst',
    // The backend's controller is its own fake, mounted under /api/projects/testing/controller in
    // testing mode (backend/app/api/testing_controller.py); tests/support/controller.ts drives it.
    CONTROLLER_URL: `${backendUrl}/api/projects/testing/controller`,
    CONTROLLER_TOKEN: FAKE_CONTROLLER_TOKEN,
    // The backend's collector is its own fake, mounted under /api/projects/testing/collector in
    // testing mode (backend/app/api/testing_collector.py), serving the readings of the scenario a
    // spec loads.
    COLLECTOR_URL: `${backendUrl}/api/projects/testing/collector`,
    COLLECTOR_TOKEN: FAKE_COLLECTOR_TOKEN,
    // A worker's specs share its backend and leave work items running, each spec in projects of
    // its own: the slot across every project never closes, and one project's closes at 3.
    WORK_PARALLELISM_MAX: String(UNBOUNDED_WORK),
    PROJECT_PARALLELISM_MAX: '3',
    WAIT_QUIET_WINDOW_SECONDS: String(NO_BATCH_SECONDS),
    // The backend's VAPID key, minted for it, as no key is committed. It pushes to subscriptions its
    // own fake push service issues, mounted under /api/projects/testing/push-service in testing mode
    // (backend/app/api/testing_push_service.py); tests/support/browser-push.ts takes them.
    VAPID_PRIVATE_KEY: generateKeyPairSync('ec', {
      namedCurve: 'P-256',
      publicKeyEncoding: { type: 'spki', format: 'pem' },
      privateKeyEncoding: { type: 'pkcs8', format: 'pem' },
    }).privateKey,
    // The five-hour halt stops every running work item (tests/work/hard-stop.spec.ts); the week's
    // keeps its default, the cooperative stop.
    FIVE_HOUR_HALT: 'hard_stop',
    // The pool guard on the backend's pool (backend/app/utils/pool_guard.py): fixtures.ts takes its
    // nestings after each test, under /api/projects/testing/pool-guard, and fails the test on any.
    POOL_GUARD: 'true',
    // The statement cap on the backend's engine (backend/app/utils/statement_cap.py): fixtures.ts
    // takes the statements over it after each test, under /api/projects/testing/statement-cap, and
    // fails the test on any.
    STATEMENT_CAP: 'true',
    // The line guard on the backend's engine (backend/app/utils/line_guard.py): fixtures.ts takes what
    // crosses the line between Agents' side and the rest after each test, under
    // /api/projects/testing/line-guard, and fails the test on any.
    LINE_GUARD: 'true',
  };
}
