import { randomBytes } from 'node:crypto';
import { rm } from 'node:fs/promises';
import { resolve } from 'node:path';
import getPort from 'get-port';
import { startAppServices, type AppServices } from '../app-services-extensions';
import { loadAppBackendEnv } from '../backend-env-extensions';
import type { ServiceLogCollector } from './backend-logs';
import { getFrontendRepoRoot, HOSTNAME, startOnFreePort, startService, viteBoundLine, type ServerHandle } from './service';

const BACKEND_READY_PATH = '/health/readyz';
const FRONTEND_READY_PATH = '/';
// Generous: workers start their services side by side on a loaded machine.
const BACKEND_STARTUP_TIMEOUT_MS = 120_000;
const FRONTEND_STARTUP_TIMEOUT_MS = 120_000;
// The ports a worker's backend tries, each refused one replaced by a fresh pick and a fresh frontend.
const BACKEND_PORT_ATTEMPTS = 5;

export type BackendServerHandle = ServerHandle;
export type FrontendServerHandle = ServerHandle;

type ServicesOptions = {
  workerIndex: number;
  backendLogs: ServiceLogCollector;
  frontendLogs: ServiceLogCollector;
  /** What the app's own services write. */
  appLogs: ServiceLogCollector;
  databaseUrl?: string;
  streamBackendLogs: boolean;
  streamFrontendLogs: boolean;
  /** The backend's first port; a fresh pick when not given. */
  backendPort?: number;
};

/**
 * The app's own services, then a worker's frontend, with what the app has in front of it, then its
 * backend. The frontend's proxy sends /api, the SSE stream included, to the backend's port, so that port
 * is picked first, and the app's services are told it as the frontend is; the backend is told the
 * origin of the page, the stage's address its links are on, since the frontend, or what is in front of
 * it, may start on another port than its first pick. The
 * backend binds its port only once its app is built, seconds after the pick: in between another
 * process can take it, another worker's backend or an outgoing connection. A backend refused its
 * port stops its frontend and the app's services, and all start again, the backend on a fresh pick,
 * up to `BACKEND_PORT_ATTEMPTS` ports.
 */
export async function startServices(
  options: ServicesOptions
): Promise<{ backend: BackendServerHandle; frontend: FrontendServerHandle; app: AppServices }> {
  const exclude: number[] = [];
  let port = options.backendPort ?? (await getPort());

  for (let attempt = 1; ; attempt++) {
    const backendUrl = `http://${HOSTNAME}:${port}`;
    const app = await startAppServices({ workerIndex: options.workerIndex, backendUrl, logs: options.appLogs });

    let frontend: FrontendServerHandle;
    try {
      const own = await startFrontend({
        workerIndex: options.workerIndex,
        backendUrl,
        logs: options.frontendLogs,
        excludePorts: [port],
        streamLogs: options.streamFrontendLogs,
        env: app.frontendEnv,
      });
      frontend = await behindFront(own, app.startFront);
    } catch (error) {
      await app.dispose();
      options.frontendLogs.log(`Frontend failed to start: ${(error as Error)?.message ?? String(error)}`);
      throw error;
    }
    options.frontendLogs.log(`Frontend listening on ${frontend.url}`);
    options.backendLogs.log(`Starting backend for frontend ${frontend.url}`);

    try {
      const backend = await startBackend(options.workerIndex, {
        logs: options.backendLogs,
        ...(options.databaseUrl ? { databaseUrl: options.databaseUrl } : {}),
        streamLogs: options.streamBackendLogs,
        port,
        frontendUrl: frontend.url,
        env: app.backendEnv,
      });
      options.backendLogs.log(`Backend listening on ${backend.url}`);
      return { backend, frontend, app };
    } catch (error) {
      await frontend.dispose();
      await app.dispose();
      // Werkzeug's words on a port it cannot bind.
      const refused = error instanceof Error && error.message.includes(`Port ${port} is in use by another program`);
      if (!refused || attempt === BACKEND_PORT_ATTEMPTS) {
        options.backendLogs.log(`Backend failed to start: ${(error as Error)?.message ?? String(error)}`);
        throw error;
      }
      options.backendLogs.log(`Port ${port} is taken; starting on another`);
      exclude.push(port);
      port = await getPort({ exclude });
    }
  }
}

/** The frontend behind the server that the app has in front of it, whose address is the page's. The two go together. */
async function behindFront(frontend: FrontendServerHandle, startFront: AppServices['startFront']): Promise<FrontendServerHandle> {
  try {
    const front = await startFront(frontend.url);
    return {
      ...front,
      dispose: async () => {
        await front.dispose();
        await frontend.dispose();
      },
    };
  } catch (error) {
    await frontend.dispose();
    throw error;
  }
}

export async function startBackend(
  workerIndex: number,
  options: {
    logs: ServiceLogCollector;
    databaseUrl?: string;
    streamLogs?: boolean;
    port?: number;
    excludePorts?: number[];
    /** The origin of the frontend it serves, the stage's address its links are on. */
    frontendUrl: string;
    /** Settings that the app's own services give it. */
    env?: NodeJS.ProcessEnv;
  }
): Promise<BackendServerHandle> {
  const port =
    typeof options.port === 'number'
      ? options.port
      : await getPort({
          exclude: options.excludePorts ?? [],
        });

  const scriptPath = resolve(getBackendRepoRoot(), './scripts/testing-server.sh');
  const args = [
    '--host',
    HOSTNAME,
    '--port',
    String(port),
    // The worker's clone of the seed database. testing-server.sh sets
    // FLASK_ENV=testing, which gives the backend its small test pool.
    ...(options.databaseUrl ? ['--database-url', options.databaseUrl] : []),
  ];

  return startService({
    workerIndex,
    port,
    serviceLabel: 'backend',
    scriptPath,
    args,
    logs: options.logs,
    readinessPath: BACKEND_READY_PATH,
    // Werkzeug's line once it has bound the port.
    boundLine: ` * Running on http://${HOSTNAME}:${port}`,
    startupTimeoutMs: BACKEND_STARTUP_TIMEOUT_MS,
    streamLogs: options.streamLogs === true,
    env: {
      ...process.env,
      ...loadAppBackendEnv(`http://${HOSTNAME}:${port}`, options.frontendUrl),
      ...options.env,
    },
  });
}

type FrontendOptions = {
  workerIndex: number;
  backendUrl: string;
  logs: ServiceLogCollector;
  excludePorts?: number[];
  streamLogs?: boolean;
  port?: number;
  /** The port given or none: a start refused it fails rather than start on another. */
  strictPort?: boolean;
  /** Settings of its server's, over the harness's own. */
  env?: NodeJS.ProcessEnv;
};

/** A frontend, on another port where its first is taken. Its backend starts after it, told the port it serves on. */
export function startFrontend(options: FrontendOptions): Promise<FrontendServerHandle> {
  return startOnFreePort((port) => startFrontendOn(port, options), {
    // Vite's words on a port it cannot bind.
    refusal: (port) => `Port ${port} is already in use`,
    logs: options.logs,
    excludePorts: options.excludePorts,
    port: options.port,
    strictPort: options.strictPort,
  });
}

async function startFrontendOn(port: number, options: FrontendOptions): Promise<FrontendServerHandle> {
  const scriptPath = resolve(getFrontendRepoRoot(), './scripts/testing-server.sh');
  // The server's own dependency cache, removed when it stops. Two dev servers
  // sharing one swap its deps/ under each other's pages on a cold start, which
  // then get 504 Outdated Optimize Dep. Named by the port alone, it would be
  // that of the server that has the port, which one refused it then removes.
  const cacheDir = resolve(getFrontendRepoRoot(), 'node_modules/.tmp/vite-playwright', `${port}-${randomBytes(4).toString('hex')}`);
  const removeCache = () => rm(cacheDir, { recursive: true, force: true });
  const args = ['--host', HOSTNAME, '--port', String(port)];
  // Serve the production build in dist/ instead of the dev server. It must be
  // built with VITE_TEST_MODE=true, or the Playwright bridges are missing.
  if (process.env.PLAYWRIGHT_PREVIEW_MODE === 'true') {
    args.push('--preview');
  }

  const handle = await startService({
    workerIndex: options.workerIndex,
    port,
    serviceLabel: 'frontend',
    scriptPath,
    args,
    logs: options.logs,
    readinessPath: FRONTEND_READY_PATH,
    boundLine: viteBoundLine(port),
    startupTimeoutMs: FRONTEND_STARTUP_TIMEOUT_MS,
    streamLogs: options.streamLogs === true,
    env: {
      ...process.env,
      BACKEND_URL: options.backendUrl,
      VITE_TEST_MODE: 'true',
      VITE_CACHE_DIR: cacheDir,
      ...options.env,
    },
  }).catch(async (error: unknown) => {
    await removeCache();
    throw error;
  });

  return {
    ...handle,
    dispose: async () => {
      await handle.dispose();
      await removeCache();
    },
  };
}

let backendRepoRootCache: string | undefined;

function getBackendRepoRoot(): string {
  if (!backendRepoRootCache) {
    backendRepoRootCache = resolve(getFrontendRepoRoot(), process.env.BACKEND_ROOT || '../backend');
  }
  return backendRepoRootCache;
}
