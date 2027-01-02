/**
 * A service a Playwright worker runs: its process started, waited for until it answers on its port,
 * its output kept in a log, and stopped with its children. servers.ts starts the worker's frontend
 * and backend with it, and the app the services of its own (../app-services-extensions.ts).
 */

import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { stripVTControlCharacters } from 'node:util';
import getPort from 'get-port';
import type { Readable } from 'node:stream';
import split2 from 'split2';
import type { ServiceLogCollector } from './backend-logs';

// The ports a service's start tries, each refused one replaced by a fresh pick.
const PORT_ATTEMPTS = 5;
const POLL_INTERVAL_MS = 200;
export const HOSTNAME = '127.0.0.1';

export type ServerHandle = {
  readonly url: string;
  readonly port: number;
  readonly process: ChildProcessWithoutNullStreams;
  dispose(): Promise<void>;
};

/**
 * A port is free when picked, and a service binds it only once it starts: in between another
 * process can take it, another worker's service or an outgoing connection, `get-port`'s lock
 * holding within one process. So a start refused its port, the given one or its own pick, picks
 * another and starts again, up to `PORT_ATTEMPTS` ports. `refusal` is what the service says of a
 * port it cannot bind.
 */
export async function startOnFreePort(
  start: (port: number) => Promise<ServerHandle>,
  options: {
    refusal: (port: number) => string;
    logs: ServiceLogCollector;
    excludePorts?: number[];
    port?: number;
    /** The port given or none: a start refused it fails rather than start on another. */
    strictPort?: boolean;
  }
): Promise<ServerHandle> {
  const exclude = [...(options.excludePorts ?? [])];
  let port = typeof options.port === 'number' ? options.port : await getPort({ exclude });

  for (let attempt = 1; ; attempt++) {
    try {
      return await start(port);
    } catch (error) {
      const refused = error instanceof Error && error.message.includes(options.refusal(port));
      if (!refused || options.strictPort === true || attempt === PORT_ATTEMPTS) throw error;
      options.logs.log(`Port ${port} is taken; starting on another`);
      exclude.push(port);
      port = await getPort({ exclude });
    }
  }
}

/** Vite's line once it has bound the port, a dev server's and a preview's alike. */
export const viteBoundLine = (port: number): string => `Local:   http://${HOSTNAME}:${port}/`;

type StartServiceOptions = {
  workerIndex: number;
  port: number;
  serviceLabel: string;
  /** The script or the program it runs. */
  scriptPath: string;
  args: string[];
  env: NodeJS.ProcessEnv;
  logs: ServiceLogCollector;
  readinessPath: string;
  /** What a line the service writes once it has bound its port holds, its colours aside; until then a ready answer there is another process's. */
  boundLine?: string;
  startupTimeoutMs: number;
  streamLogs: boolean;
};

export async function startService(options: StartServiceOptions): Promise<ServerHandle> {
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
  serviceLabel: string;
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

/** Whether the service has written a line that holds `line`, in colours or not, on either stream, from the call on; always, given none. */
function watchFor(child: ChildProcessWithoutNullStreams, line: string | undefined): () => boolean {
  if (line === undefined) {
    return () => true;
  }
  let seen = false;
  for (const stream of [child.stdout, child.stderr]) {
    stream.pipe(split2()).on('data', (text: string) => {
      seen ||= stripVTControlCharacters(text).includes(line);
    });
  }
  return () => seen;
}

async function terminateProcess(
  child: ChildProcessWithoutNullStreams,
  workerIndex: number,
  serviceLabel: string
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
  serviceLabel: string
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

function formatPrefix(workerIndex: number, serviceLabel: string): string {
  return `[worker-${workerIndex} ${serviceLabel}]`;
}

function capitalize(value: string): string {
  return `${value.charAt(0).toUpperCase()}${value.slice(1)}`;
}

function serviceShouldLogLifecycle(serviceLabel: string): boolean {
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

export function getFrontendRepoRoot(): string {
  if (!frontendRepoRootCache) {
    const currentDir = dirname(fileURLToPath(import.meta.url));
    frontendRepoRootCache = resolve(currentDir, '../../..');
  }
  return frontendRepoRootCache;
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
