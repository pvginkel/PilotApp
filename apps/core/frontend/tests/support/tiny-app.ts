/**
 * The tests' tiny app, which stands for no app of Pilot's: a page that is each app of the list which the suite's Core
 * and its shell have in the place of their own (../tiny-app/apps.json), and the program that serves it and has the
 * harbour's backend (apps/core/backend/tests/support/tiny_site.py), one a worker.
 */

import { execFileSync } from 'node:child_process';
import { resolve } from 'node:path';
import type { ServiceLogCollector } from './process/backend-logs';
import { getFrontendRepoRoot, HOSTNAME, startOnFreePort, startService, type ServerHandle } from './process/service';

const BACKEND = resolve(getFrontendRepoRoot(), '../backend');

/** The apps that a Core of the suite's knows beside itself. */
export const TINY_LIST = resolve(getFrontendRepoRoot(), 'tests/tiny-app/apps.json');

/** What the harbour signs in to Core with, as itself (apps/core/backend/tests/support/tiny_app.py). */
export const HARBOUR_CLIENT_ID = 'example-harbour';

const PAGE = resolve(getFrontendRepoRoot(), 'node_modules/.tmp/tiny-app');

const STARTUP_TIMEOUT_MS = 120_000;

/** Builds the page, once a run. */
export function buildTinyPage(): void {
  const root = getFrontendRepoRoot();
  execFileSync(resolve(root, 'node_modules/.bin/vite'), ['build', '--config', 'tests/tiny-app/vite.config.ts', '--logLevel', 'warn'], {
    cwd: root,
    env: { ...process.env, NODE_ENV: 'production' },
    stdio: 'inherit',
  });
}

/** Starts it for the Core that is to serve at `coreUrl`. */
export function startTinySite({ workerIndex, coreUrl, logs }: { workerIndex: number; coreUrl: string; logs: ServiceLogCollector }): Promise<ServerHandle> {
  const start = (port: number) =>
    startService({
      workerIndex,
      port,
      serviceLabel: 'tiny app',
      scriptPath: 'uv',
      args: ['run', '--directory', BACKEND, 'python', '-m', 'tests.support.tiny_site', '--port', String(port), '--page', PAGE, '--core', coreUrl],
      logs,
      readinessPath: '/ready',
      // Werkzeug's line once it has bound the port.
      boundLine: ` * Running on http://${HOSTNAME}:${port}`,
      startupTimeoutMs: STARTUP_TIMEOUT_MS,
      streamLogs: false,
      env: process.env,
    });
  // Werkzeug's words on a port it cannot bind.
  return startOnFreePort(start, { refusal: (port) => `Port ${port} is in use by another program`, logs });
}
