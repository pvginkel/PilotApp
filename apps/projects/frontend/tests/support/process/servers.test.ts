/**
 * A worker's frontend as it starts (servers.ts). One that fails to says why: its error carries what
 * the server wrote, which the worker's failed fixture keeps nowhere else. One refused its port, which
 * another worker's frontend took after it was picked, takes no answer there for its own and starts on
 * another. Each pre-bundles the app's dependencies into a cache of its own: sharing one, two servers
 * starting cold swap its deps/ under each other's first pages. Each server here is a real one, the dev
 * server, with no backend behind it. A backend refused its port is
 * tests/infrastructure/server-start.spec.ts's, since it takes the run's database, and so is a shell,
 * since it takes its build.
 */

import { existsSync } from 'node:fs';
import { createServer } from 'node:http';
import type { AddressInfo } from 'node:net';
import { dirname, resolve } from 'node:path';
import { describe, expect, onTestFinished, test } from 'vitest';
import { createFrontendLogCollector, type FrontendLogCollector } from './backend-logs';
import { startFrontend, type FrontendServerHandle } from './servers';
import { getFrontendRepoRoot } from './service';

// What a server stopped is given to go, its cache with it, which a loaded node may be long about.
const STOP = 60_000;

// The worker's number is a word of the log's lines alone, and nothing listens where the backend would.
const WORKER = { workerIndex: 0, backendUrl: 'http://127.0.0.1:9' };

/** A port that another server holds until the test's end, which answers nothing. */
async function takenPort(): Promise<number> {
  const server = createServer();
  onTestFinished(async () => {
    const closed = new Promise((done) => server.close(done));
    server.closeAllConnections();
    await closed;
  });
  await new Promise<void>((listening, failed) => {
    server.once('error', failed);
    server.listen(0, '127.0.0.1', listening);
  });
  return (server.address() as AddressInfo).port;
}

/** What the servers of a test write. */
function ownLogs(): FrontendLogCollector {
  const logs = createFrontendLogCollector({ workerIndex: WORKER.workerIndex, streamToConsole: false });
  onTestFinished(() => logs.dispose());
  return logs;
}

/** A frontend that runs until the test's end. */
async function ownFrontend(logs: FrontendLogCollector, port?: number): ReturnType<typeof startFrontend> {
  const frontend = await startFrontend({ ...WORKER, logs, port });
  onTestFinished(() => frontend.dispose(), STOP);
  return frontend;
}

/** The pre-bundled dependencies that the app's entry takes, each by its path from the app's folder. */
async function depsOf(frontend: FrontendServerHandle): Promise<string[]> {
  // Its root leads to the app's page, wherever that is.
  const { url } = await fetch(frontend.url);
  // The app's entry, whose imports the server names by their addresses, bundled yet or not.
  const entry = await (await fetch(new URL('src/main.tsx', url))).text();
  return [...entry.matchAll(/"([^"?]*\/deps\/[^"?]*)/g)].map(([, path]) => path.replace(new URL(url).pathname, ''));
}

describe('A service that fails to start', () => {
  test('says why: its exit and, below it, its own output, the dev server’s on a taken port', async () => {
    const port = await takenPort();

    await expect(startFrontend({ ...WORKER, logs: ownLogs(), port, strictPort: true })).rejects.toThrow(
      new RegExp(
        String.raw`frontend\] process exited before ready \(code=1, signal=null\)\n` +
          String.raw`[\s\S]*\[stderr\] Port: ${port}\n` +
          String.raw`[\s\S]*\[stderr\] .*Port ${port} is already in use`
      )
    );
  });
});

describe('A frontend refused its port', () => {
  test('starts on another, and leaves the frontend there its dependencies', async () => {
    const other = await ownFrontend(ownLogs());
    const { port } = other;
    const bundled = dirname(resolve(getFrontendRepoRoot(), (await depsOf(other))[0]));
    await expect.poll(() => existsSync(bundled), { timeout: STOP }).toBe(true);
    const logs = ownLogs();

    const frontend = await ownFrontend(logs, port);

    expect(logs.getBufferedLines().join('\n')).toMatch(new RegExp(String.raw`\[stderr\] .*Port ${port} is already in use`));
    expect(frontend.port).not.toBe(port);
    expect(frontend.url).toBe(`http://127.0.0.1:${frontend.port}`);
    expect((await fetch(frontend.url)).ok).toBe(true);
    expect(existsSync(bundled)).toBe(true);
  });
});

describe('The dev server', () => {
  test('serves the pre-bundled dependencies from its own cache', async () => {
    const frontend = await ownFrontend(ownLogs());
    const deps = await depsOf(frontend);

    expect(deps).not.toHaveLength(0);
    const ownCache = new RegExp(`^node_modules/\\.tmp/vite-playwright/${frontend.port}-\\w+/deps/`);
    expect(deps.filter((path) => !ownCache.test(path))).toEqual([]);
  });
});
