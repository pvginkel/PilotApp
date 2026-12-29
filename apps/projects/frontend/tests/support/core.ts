/**
 * Core, as a Playwright worker runs it beside its backend: the real one, in its test mode, in which
 * the Keycloak that it signs people in by is a fake that it serves itself
 * (apps/core/backend/app/services/fake_keycloak.py). The page's origin passes /api/core/ on to it
 * (vite-proxy-extensions.ts), and the browser goes to that Keycloak's form at Core's own port. It is
 * a process in an environment of its own, on a database of its own, and nothing of it is imported.
 */

import { randomBytes } from 'node:crypto';
import { resolve } from 'node:path';
import { cloneSeed, dropDatabase, databaseUrl, RUN_PREFIX_VARIABLE, type Seed } from './helpers/pg-admin';
import type { ServiceLogCollector } from './process/backend-logs';
import { getFrontendRepoRoot, HOSTNAME, startOnFreePort, startService, type ServerHandle } from './process/service';

const CORE_BACKEND = resolve(getFrontendRepoRoot(), '../../core/backend');

/** What each worker's Core has its database from, made once a run (global-setup-extensions.ts). */
export const CORE_SEED: Seed = { name: 'core_seed', backendRoot: CORE_BACKEND };

/** What the worker's backend signs in to its Core with, as itself. Invented, as the rest. */
export const PROJECTS_CLIENT = { client_id: 'pilot-app-projects', client_secret: 'playwright-projects-secret' };

// Generous, as the backend's: workers start their services side by side on a loaded machine.
const STARTUP_TIMEOUT_MS = 120_000;

/**
 * A Core with sign-in on, once it can sign somebody in and knows the backend's client, and its database,
 * which goes with it.
 */
export async function startCore(options: {
  workerIndex: number;
  logs: ServiceLogCollector;
  /** Its first port; a fresh pick when not given. */
  port?: number;
}): Promise<ServerHandle> {
  const { workerIndex, logs, port } = options;
  const database = await cloneSeed(process.env[RUN_PREFIX_VARIABLE]!, `core_${randomBytes(4).toString('hex')}`, CORE_SEED);
  logs.log(`Core is on database ${database}`);
  try {
    const core = await startOnFreePort((picked) => startCoreOn(picked, { workerIndex, logs, database }), {
      // Werkzeug's words on a port it cannot bind.
      refusal: (refused) => `Port ${refused} is in use by another program`,
      logs,
      port,
    });
    try {
      await addService(core.url, PROJECTS_CLIENT);
    } catch (error) {
      await core.dispose();
      throw error;
    }
    return {
      ...core,
      dispose: async () => {
        await core.dispose();
        await dropDatabase(database);
      },
    };
  } catch (error) {
    await dropDatabase(database);
    throw error;
  }
}

/** Gives Core's Keycloak a client that a service signs in as itself with, as an editor. */
async function addService(coreUrl: string, client: typeof PROJECTS_CLIENT): Promise<void> {
  const answer = await fetch(`${coreUrl}/api/core/testing/keycloak/services`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...client, roles: ['editor'] }),
  });
  if (!answer.ok) throw new Error(`Core's Keycloak took no client: ${answer.status} ${await answer.text()}`);
}

function startCoreOn(port: number, options: { workerIndex: number; logs: ServiceLogCollector; database: string }): Promise<ServerHandle> {
  const url = `http://${HOSTNAME}:${port}`;
  return startService({
    workerIndex: options.workerIndex,
    port,
    serviceLabel: 'core',
    scriptPath: resolve(CORE_BACKEND, 'scripts/testing-server.sh'),
    args: ['--host', HOSTNAME, '--port', String(port), '--database-url', databaseUrl(options.database)],
    logs: options.logs,
    // It answers this once it has read its Keycloak's keys, for which it first has to be up itself.
    readinessPath: '/api/core/public/sign-in',
    // Werkzeug's line once it has bound the port.
    boundLine: ` * Running on ${url}`,
    startupTimeoutMs: STARTUP_TIMEOUT_MS,
    streamLogs: false,
    env: {
      ...process.env,
      OIDC_ENABLED: 'true',
      OIDC_ISSUER_URL: `${url}/api/core/testing/keycloak`,
      // Invented: Core and the Keycloak it serves both take them from here.
      OIDC_CLIENT_ID: 'pilot-app',
      OIDC_CLIENT_SECRET: 'playwright-core-secret',
      PROJECTS_CLIENT_ID: PROJECTS_CLIENT.client_id,
      // The suite's pages are served over plain HTTP.
      OIDC_COOKIE_SECURE: 'false',
    },
  });
}
