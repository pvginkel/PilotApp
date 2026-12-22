import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process';
import { rm } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import getPort from 'get-port';
import type { Readable } from 'node:stream';
import split2 from 'split2';
import { loadAppBackendEnv } from '../backend-env-extensions';
import type { ServiceLogCollector } from './backend-logs';

const BACKEND_READY_PATH = '/health/readyz';
const FRONTEND_READY_PATH = '/';
// Generous: workers start their services side by side on a loaded machine.
const BACKEND_STARTUP_TIMEOUT_MS = 120_000;
const FRONTEND_STARTUP_TIMEOUT_MS = 120_000;
// The ports a frontend's start tries, each refused one replaced by a fresh pick.
const FRONTEND_PORT_ATTEMPTS = 5;
// The ports a worker's backend tries, each refused one replaced by a fresh pick and a fresh frontend.
const BACKEND_PORT_ATTEMPTS = 5;
const POLL_INTERVAL_MS = 200;
const HOSTNAME = '127.0.0.1';

type ServerHandle = {
  readonly url: string;
  readonly port: number;
  readonly process: ChildProcessWithoutNullStreams;
  dispose(): Promise<void>;
};

export type BackendServerHandle = ServerHandle;
export type FrontendServerHandle = ServerHandle;

type ServicesOptions = {
  workerIndex: number;
  backendLogs: ServiceLogCollector;
  frontendLogs: ServiceLogCollector;
  databaseUrl?: string;
  streamBackendLogs: boolean;
  streamFrontendLogs: boolean;
  /** The backend's first port; a fresh pick when not given. */
  backendPort?: number;
};

/**
 * A worker's frontend, then its backend. The frontend's proxy sends /api, the SSE stream included,
 * to the backend's port, so that port is picked first; the backend is told the frontend's origin,
 * the stage's address its links are on, since the frontend may start on another port than its
 * first pick. The backend binds its port only once its app is built, seconds after the pick: in
 * between another process can take it, another worker's backend or an outgoing connection. A
 * backend refused its port stops its frontend, and both start again, the backend on a fresh pick,
 * up to `BACKEND_PORT_ATTEMPTS` ports.
 */
export async function startServices(
  options: ServicesOptions
): Promise<{ backend: BackendServerHandle; frontend: FrontendServerHandle }> {
  const exclude: number[] = [];
  let port = options.backendPort ?? (await getPort());

  for (let attempt = 1; ; attempt++) {
    let frontend: FrontendServerHandle;
    try {
      frontend = await startFrontend({
        workerIndex: options.workerIndex,
        backendUrl: `http://${HOSTNAME}:${port}`,
        logs: options.frontendLogs,
        excludePorts: [port],
        streamLogs: options.streamFrontendLogs,
      });
    } catch (error) {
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
        frontendVersionUrl: `${frontend.url}/version.json`,
      });
      options.backendLogs.log(`Backend listening on ${backend.url}`);
      return { backend, frontend };
    } catch (error) {
      await frontend.dispose();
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
    frontendVersionUrl?: string;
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
      // Disable real OIDC in tests — the testing service endpoints
      // (/api/testing/auth/*) provide auth simulation regardless of this flag.
      // Without this override, OIDC_ENABLED=true from .env causes the
      // before_request hook to attempt real token validation → 401.
      OIDC_ENABLED: 'false',
      ...(options.frontendVersionUrl
        ? { FRONTEND_VERSION_URL: options.frontendVersionUrl }
        : {}),
      ...loadAppBackendEnv(`http://${HOSTNAME}:${port}`, options.frontendUrl),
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
};

/**
 * A port is free when picked, and the dev server binds it only once it starts: in between another
 * process can take it, another worker's service or an outgoing connection, `get-port`'s lock
 * holding within one process. So a start refused its port, the given one or its own pick, picks
 * another and starts again, up to `FRONTEND_PORT_ATTEMPTS` ports. Its backend starts after it,
 * told the port it serves on.
 */
export async function startFrontend(options: FrontendOptions): Promise<FrontendServerHandle> {
  const exclude = [...(options.excludePorts ?? [])];
  let port = typeof options.port === 'number' ? options.port : await getPort({ exclude });

  for (let attempt = 1; ; attempt++) {
    try {
      return await startFrontendOn(port, options);
    } catch (error) {
      const refused = error instanceof Error && error.message.includes(`Port ${port} is already in use`);
      if (!refused || options.strictPort === true || attempt === FRONTEND_PORT_ATTEMPTS) throw error;
      options.logs.log(`Port ${port} is taken; starting on another`);
      exclude.push(port);
      port = await getPort({ exclude });
    }
  }
}

async function startFrontendOn(port: number, options: FrontendOptions): Promise<FrontendServerHandle> {
  const scriptPath = resolve(getFrontendRepoRoot(), './scripts/testing-server.sh');
  // The server's own dependency cache, removed when it stops. Two dev servers
  // sharing one swap its deps/ under each other's pages on a cold start, which
  // then get 504 Outdated Optimize Dep.
  const cacheDir = resolve(getFrontendRepoRoot(), 'node_modules/.tmp/vite-playwright', String(port));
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
    startupTimeoutMs: FRONTEND_STARTUP_TIMEOUT_MS,
    streamLogs: options.streamLogs === true,
    env: {
      ...process.env,
      BACKEND_URL: options.backendUrl,
      VITE_TEST_MODE: 'true',
      VITE_CACHE_DIR: cacheDir,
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

type ServiceLabel = 'backend' | 'frontend';

type StartServiceOptions = {
  workerIndex: number;
  port: number;
  serviceLabel: ServiceLabel;
  scriptPath: string;
  args: string[];
  env: NodeJS.ProcessEnv;
  logs: ServiceLogCollector;
  readinessPath: string;
  /** The line the service writes once it has bound its port; until then a ready answer there is another process's. */
  boundLine?: string;
  startupTimeoutMs: number;
  streamLogs: boolean;
};

async function startService(options: StartServiceOptions): Promise<ServerHandle> {
  const url = `http://${HOSTNAME}:${options.port}`;
  const readinessUrl = buildReadinessUrl(url, options.readinessPath);

  const logLifecycle = options.streamLogs;
  if (logLifecycle) {
    console.log(
      `${formatPrefix(options.workerIndex, options.serviceLabel)} Starting ${options.serviceLabel}: ${options.scriptPath} ${options.args.join(' ')}`
    );
  }

  const child = spawn(options.scriptPath, options.args, {
    cwd: getFrontendRepoRoot(),
    env: options.env,
    stdio: ['pipe', 'pipe', 'pipe'],
    // Own process group, so stopping a service stops its children too
    // (uv's Python, Vite's workers); see signalProcessGroup.
    detached: true,
  }) as ChildProcessWithoutNullStreams;

  registerForCleanup(child);
  // From the spawn on, so that a start that fails keeps what the service said.
  options.logs.attachStream(child.stdout, 'stdout');
  options.logs.attachStream(child.stderr, 'stderr');
  const startupStart = performance.now();

  if (options.streamLogs) {
    streamProcessOutput(child, options.workerIndex, options.serviceLabel);
  }

  await waitForStartup({
    workerIndex: options.workerIndex,
    process: child,
    readinessUrl,
    boundLine: options.boundLine,
    serviceLabel: options.serviceLabel,
    startupTimeoutMs: options.startupTimeoutMs,
    logs: options.logs,
  });

  const startupMs = Math.round(performance.now() - startupStart);
  console.log(
    `${formatPrefix(options.workerIndex, options.serviceLabel)} ${capitalize(options.serviceLabel)} ready at ${url} (${startupMs}ms)`
  );

  return {
    url,
    port: options.port,
    process: child,
    dispose: () => terminateProcess(child, options.workerIndex, options.serviceLabel),
  };
}

function buildReadinessUrl(baseUrl: string, path: string): string {
  return new URL(path, ensureTrailingSlash(baseUrl)).toString();
}

function ensureTrailingSlash(url: string): string {
  return url.endsWith('/') ? url : `${url}/`;
}

async function waitForStartup({
  workerIndex,
  process,
  readinessUrl,
  boundLine,
  serviceLabel,
  startupTimeoutMs,
  logs,
}: {
  workerIndex: number;
  process: ChildProcessWithoutNullStreams;
  readinessUrl: string;
  boundLine: string | undefined;
  serviceLabel: ServiceLabel;
  startupTimeoutMs: number;
  logs: ServiceLogCollector;
}) {
  const start = performance.now();
  // A start that fails says why: the service's output so far, after the error's own line.
  const output = () => `\n${logs.getBufferedLines().join('\n')}`;
  const bound = watchFor(process, boundLine);

  const exitPromise = new Promise<never>((_, reject) => {
    // 'close', not 'exit': it comes once the service's output is read to its end.
    process.once('close', (code, signal) => {
      reject(
        new Error(
          `${formatPrefix(workerIndex, serviceLabel)} process exited before ready (code=${code}, signal=${signal})${output()}`
        )
      );
    });
    process.once('error', error => {
      reject(
        new Error(
          `${formatPrefix(workerIndex, serviceLabel)} process failed to start: ${error instanceof Error ? error.message : String(error)}`
        )
      );
    });
  });

  const poll = async () => {
    // The last non-OK answer goes into the timeout error, so a failing
    // readiness check names itself. A 503 is not ready.
    let lastStatus = 0;
    let lastBody = '';
    while (performance.now() - start < startupTimeoutMs) {
      const fetchStart = performance.now();
      if (bound()) {
        try {
          const response = await fetch(readinessUrl, {
            method: 'GET',
            cache: 'no-store',
          });
          if (response.ok) {
            return;
          }
          lastStatus = response.status;
          lastBody = await response.text().catch(() => '');
        } catch {
          // Service not ready yet; retry until timeout.
        }
      }

      // Sleep only what is left of the interval after a slow fetch.
      const remaining = POLL_INTERVAL_MS - (performance.now() - fetchStart);
      if (remaining > 0) {
        await new Promise(resolve => setTimeout(resolve, remaining));
      }
    }

    const detail = !bound()
      ? ` (it never wrote "${boundLine}")`
      : lastStatus
        ? ` (last response: ${lastStatus} ${lastBody.slice(0, 500)})`
        : '';
    throw new Error(
      `${formatPrefix(workerIndex, serviceLabel)} Timed out waiting for readiness at ${readinessUrl}${detail}${output()}`
    );
  };

  await Promise.race([exitPromise, poll()]);
}

/** Whether the service has written `line`, on either stream, from the call on; always, given none. */
function watchFor(child: ChildProcessWithoutNullStreams, line: string | undefined): () => boolean {
  if (line === undefined) {
    return () => true;
  }
  let seen = false;
  for (const stream of [child.stdout, child.stderr]) {
    stream.pipe(split2()).on('data', (text: string) => {
      seen ||= text === line;
    });
  }
  return () => seen;
}

async function terminateProcess(
  child: ChildProcessWithoutNullStreams,
  workerIndex: number,
  serviceLabel: ServiceLabel
) {
  if (child.exitCode !== null || child.signalCode) {
    return;
  }

  const logLifecycle = serviceShouldLogLifecycle(serviceLabel);
  if (logLifecycle) {
    console.log(`${formatPrefix(workerIndex, serviceLabel)} Stopping process (pid=${child.pid})`);
  }

  signalProcessGroup(child, 'SIGTERM');

  const exited = await waitForExit(child, 5_000);

  if (!exited) {
    console.warn(
      `${formatPrefix(workerIndex, serviceLabel)} Process did not exit after SIGTERM; sending SIGKILL`
    );
    signalProcessGroup(child, 'SIGKILL');
    await waitForExit(child, 5_000);
  }
}

/**
 * Signal the service's whole process group (a negative PID), which `detached:
 * true` gave it, so no child outlives the service and holds its port. Falls
 * back to the process alone if the group is already gone.
 */
function signalProcessGroup(child: ChildProcessWithoutNullStreams, signal: NodeJS.Signals): void {
  try {
    process.kill(-child.pid!, signal);
  } catch {
    child.kill(signal);
  }
}

function streamProcessOutput(
  child: ChildProcessWithoutNullStreams,
  workerIndex: number,
  serviceLabel: ServiceLabel
): void {
  const attach = (stream: Readable, source: 'stdout' | 'stderr') => {
    const lineStream = stream.pipe(split2());
    const prefix = `${formatPrefix(workerIndex, serviceLabel)}[${source}]`;

    const handleLine = (line: string) => {
      process.stdout.write(`${prefix} ${line}\n`);
    };

    lineStream.on('data', handleLine);
    lineStream.on('error', (error: unknown) => {
      process.stdout.write(
        `${prefix} <<stream error>> ${error instanceof Error ? error.message : String(error)}\n`
      );
    });

    const cleanup = () => {
      lineStream.off('data', handleLine);
      lineStream.destroy();
    };

    child.once('exit', cleanup);
    child.once('error', cleanup);
  };

  attach(child.stdout, 'stdout');
  attach(child.stderr, 'stderr');
}

function formatPrefix(workerIndex: number, serviceLabel: ServiceLabel): string {
  return `[worker-${workerIndex} ${serviceLabel}]`;
}

function capitalize(value: string): string {
  return `${value.charAt(0).toUpperCase()}${value.slice(1)}`;
}

function serviceShouldLogLifecycle(serviceLabel: ServiceLabel): boolean {
  if (serviceLabel === 'backend') {
    return process.env.PLAYWRIGHT_BACKEND_LOG_STREAM === 'true';
  }
  if (serviceLabel === 'frontend') {
    return process.env.PLAYWRIGHT_FRONTEND_LOG_STREAM === 'true';
  }
  return false;
}

async function waitForExit(
  child: ChildProcessWithoutNullStreams,
  timeoutMs: number
): Promise<boolean> {
  if (child.exitCode !== null || child.signalCode) {
    return true;
  }

  return new Promise(resolve => {
    const timeout = setTimeout(() => {
      child.removeListener('exit', onExit);
      resolve(false);
    }, timeoutMs);

    const onExit = () => {
      clearTimeout(timeout);
      resolve(true);
    };

    child.once('exit', onExit);
  });
}

let frontendRepoRootCache: string | undefined;
let backendRepoRootCache: string | undefined;

function getFrontendRepoRoot(): string {
  if (!frontendRepoRootCache) {
    const currentDir = dirname(fileURLToPath(import.meta.url));
    frontendRepoRootCache = resolve(currentDir, '../../..');
  }
  return frontendRepoRootCache;
}

function getBackendRepoRoot(): string {
  if (!backendRepoRootCache) {
    backendRepoRootCache = resolve(getFrontendRepoRoot(), process.env.BACKEND_ROOT || '../backend');
  }
  return backendRepoRootCache;
}

const activeChildren = new Set<ChildProcessWithoutNullStreams>();
let cleanupHookRegistered = false;

function registerForCleanup(child: ChildProcessWithoutNullStreams): void {
  activeChildren.add(child);
  child.once('exit', () => {
    activeChildren.delete(child);
  });

  if (!cleanupHookRegistered) {
    cleanupHookRegistered = true;

    // The worker is going away and can't wait for a graceful stop, so kill
    // each service's process group outright.
    const shutdown = () => {
      for (const proc of activeChildren) {
        signalProcessGroup(proc, 'SIGKILL');
      }
    };

    process.once('exit', shutdown);
    process.once('SIGINT', () => {
      shutdown();
      process.exit(130);
    });
    process.once('SIGTERM', () => {
      shutdown();
      process.exit(143);
    });
  }
}
