/**
 * Core's page, the shell, in whose frame each worker has the app: the real one, in a build in test mode with its own list
 * of the apps (`pnpm build:own-apps` of apps/core/frontend), which a server of its own serves in front of the app's
 * frontend, whether that is a build too or the dev server. Its address is the one of the worker's pages, and it passes on
 * what is not its own: Core's API to the worker's Core, and the app's page, its API and the editors to the app's frontend.
 */

import { execFileSync } from 'node:child_process';
import { resolve } from 'node:path';
import type { ServiceLogCollector } from './process/backend-logs';
import { getFrontendRepoRoot, HOSTNAME, startOnFreePort, startService, viteBoundLine, type ServerHandle } from './process/service';

const CORE_FRONTEND = resolve(getFrontendRepoRoot(), '../../core/frontend');

// Generous, as the frontend's: workers start their services side by side on a loaded machine.
const STARTUP_TIMEOUT_MS = 120_000;

/** Builds it, once a run. */
export function buildShell(): void {
  console.log("🐚 Building the shell that the app's page is in");
  try {
    execFileSync('pnpm', ['build:own-apps'], { cwd: CORE_FRONTEND, stdio: 'pipe' });
  } catch (error) {
    const { stdout, stderr } = error as { stdout: Buffer; stderr: Buffer };
    throw new Error(`The shell's page did not build, which every Playwright worker runs (pnpm build:own-apps in ${CORE_FRONTEND}):\n${stdout}${stderr}`, {
      cause: error,
    });
  }
}

/** Starts it in front of the app's frontend at `appsUrl`, with the Core at `coreUrl`. */
export function startShell(options: {
  workerIndex: number;
  logs: ServiceLogCollector;
  coreUrl: string;
  appsUrl: string;
  /** Its first port; a fresh pick when not given. */
  port?: number;
}): Promise<ServerHandle> {
  const { workerIndex, logs, coreUrl, appsUrl, port: first } = options;
  const startOn = (port: number) =>
    startService({
      workerIndex,
      port,
      serviceLabel: 'shell',
      scriptPath: resolve(CORE_FRONTEND, 'node_modules/.bin/vite'),
      // By the settings in its folder, which say where the build is.
      args: ['preview', CORE_FRONTEND, '--host', HOSTNAME, '--port', String(port), '--strictPort'],
      logs,
      readinessPath: '/',
      boundLine: viteBoundLine(port),
      startupTimeoutMs: STARTUP_TIMEOUT_MS,
      streamLogs: false,
      env: { ...process.env, VITE_TEST_MODE: 'true', TEST_MODE_APPS: 'own', BACKEND_URL: coreUrl, APPS_URL: appsUrl },
    });
  // Vite's words on a port it cannot bind.
  return startOnFreePort(startOn, { refusal: (port) => `Port ${port} is already in use`, logs, port: first });
}
