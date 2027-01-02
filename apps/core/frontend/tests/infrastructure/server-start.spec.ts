/**
 * How a worker's services start (tests/support/process/servers.ts). One refused its port, which
 * another process took after it was picked, takes no answer there for its own, says so in its error
 * and starts again on another: a frontend by itself, and a backend with its frontend. And
 * each dev server pre-bundles the app's dependencies into a cache of its own: sharing one, two servers
 * starting cold swap its deps/ under each other's first pages. No browser and no worker's services:
 * the plain test of @playwright/test, so that the worker starts none for it, a backend here serving a
 * clone of the run's seed of its own.
 */

import { createServer, type Server } from 'node:http';
import { expect, test } from '@playwright/test';
import { cloneSeed, databaseUrl, dropDatabase, RUN_PREFIX_VARIABLE } from '../support/helpers/pg-admin';
import { createBackendLogCollector, createFrontendLogCollector, createServiceLogCollector } from '../support/process/backend-logs';
import { startBackend, startFrontend, startServices } from '../support/process/servers';

// Nothing listens there.
const NOWHERE = 'http://127.0.0.1:9';

function listen(server: Server): Promise<number> {
  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const address = server.address();
      if (address === null || typeof address === 'string') {
        reject(new Error(`No port for ${String(address)}`));
        return;
      }
      resolve(address.port);
    });
  });
}

// Another process on the port, which answers nothing.
function holder() {
  return createServer(() => {});
}

// Another worker's service on the port: it answers every request, the readiness check included.
function answeringHolder() {
  return createServer((_, response) => response.end('held'));
}

function release(server: Server) {
  server.close();
  server.closeAllConnections();
}

// What the service of a test writes, kept for its assertions.
function log() {
  return { workerIndex: test.info().workerIndex, streamToConsole: false };
}

// A database of the test's own, cloned from the run's seed as a worker's is.
function cloneOwn(): Promise<string> {
  return cloneSeed(process.env[RUN_PREFIX_VARIABLE]!, `start${test.info().parallelIndex}`);
}

test.describe('A frontend refused its port', () => {
  test('starts on another', { tag: '@harness' }, async () => {
    const taken = answeringHolder();
    const port = await listen(taken);
    const logs = createFrontendLogCollector(log());

    try {
      const frontend = await startFrontend({ workerIndex: test.info().workerIndex, backendUrl: NOWHERE, logs, port });
      try {
        expect(logs.getBufferedLines().join('\n')).toMatch(new RegExp(String.raw`\[stderr\] .*Port ${port} is already in use`));
        expect(frontend.port).not.toBe(port);
        expect(frontend.url).toBe(`http://127.0.0.1:${frontend.port}`);
        expect((await fetch(frontend.url)).ok).toBe(true);
      } finally {
        await frontend.dispose();
      }
    } finally {
      logs.dispose();
      release(taken);
    }
  });

  test('says why, where it may take no other', { tag: '@harness' }, async () => {
    const taken = holder();
    const port = await listen(taken);
    const logs = createFrontendLogCollector(log());

    try {
      await expect(
        startFrontend({ workerIndex: test.info().workerIndex, backendUrl: NOWHERE, logs, port, strictPort: true })
      ).rejects.toThrow(
        new RegExp(
          String.raw`frontend\] process exited before ready \(code=1, signal=null\)\n` +
            String.raw`[\s\S]*\[stderr\] .*Port ${port} is already in use`
        )
      );
    } finally {
      logs.dispose();
      release(taken);
    }
  });
});

test.describe('The dev server', () => {
  const previewMode = process.env.PLAYWRIGHT_PREVIEW_MODE;

  // On the whole suite's run a frontend is a server of the production build.
  test.beforeEach(() => {
    delete process.env.PLAYWRIGHT_PREVIEW_MODE;
  });

  test.afterEach(() => {
    if (previewMode !== undefined) process.env.PLAYWRIGHT_PREVIEW_MODE = previewMode;
  });

  test('serves the pre-bundled dependencies from its own cache', { tag: '@harness' }, async () => {
    const logs = createFrontendLogCollector(log());
    const frontend = await startFrontend({ workerIndex: test.info().workerIndex, backendUrl: NOWHERE, logs });

    try {
      // The app's entry, whose imports the server names by their addresses, bundled yet or not.
      const entry = await (await fetch(`${frontend.url}/src/main.tsx`)).text();
      const deps = [...entry.matchAll(/"([^"?]*\/deps\/[^"?]*)/g)].map(([, path]) => path);

      expect(deps).not.toHaveLength(0);
      const ownCache = new RegExp(`^/node_modules/\\.tmp/vite-playwright/${frontend.port}-\\w+/deps/`);
      expect(deps.filter((path) => !ownCache.test(path))).toEqual([]);
    } finally {
      await frontend.dispose();
      logs.dispose();
    }
  });
});

test.describe('A backend refused its port', () => {
  test('fails, the answer of the server that holds it no readiness of its own', { tag: '@harness' }, async () => {
    const taken = answeringHolder();
    const port = await listen(taken);
    const database = await cloneOwn();
    const logs = createBackendLogCollector(log());

    try {
      await expect(
        startBackend(test.info().workerIndex, { logs, databaseUrl: databaseUrl(database), port, frontendUrl: NOWHERE })
      ).rejects.toThrow(
        new RegExp(
          String.raw`backend\] process exited before ready \(code=1, signal=null\)\n` +
            String.raw`[\s\S]*\[stderr\] Port ${port} is in use by another program`
        )
      );
    } finally {
      logs.dispose();
      release(taken);
      await dropDatabase(database);
    }
  });

  test('starts again on another, its frontend with it, proxying to it', { tag: '@harness' }, async () => {
    const taken = answeringHolder();
    const port = await listen(taken);
    const database = await cloneOwn();
    const backendLogs = createBackendLogCollector(log());
    const frontendLogs = createFrontendLogCollector(log());
    const appLogs = createServiceLogCollector({ ...log(), attachmentName: 'app-services.log', serviceLabel: 'app-services' });
    let services: Awaited<ReturnType<typeof startServices>> | undefined;

    try {
      services = await startServices({
        workerIndex: test.info().workerIndex,
        backendLogs,
        frontendLogs,
        appLogs,
        databaseUrl: databaseUrl(database),
        streamBackendLogs: false,
        streamFrontendLogs: false,
        backendPort: port,
      });

      expect(backendLogs.getBufferedLines().join('\n')).toContain(`Port ${port} is taken; starting on another`);
      expect(services.backend.port).not.toBe(port);
      const direct = await fetch(`${services.backend.url}/api/core/ui/docs/openapi.json`);
      const proxied = await fetch(`${services.frontend.url}/api/core/ui/docs/openapi.json`);
      expect(direct.status).toBe(200);
      expect(proxied.status).toBe(200);
      expect(await proxied.text()).toBe(await direct.text());
    } finally {
      await services?.frontend.dispose();
      await services?.app.dispose();
      await services?.backend.dispose();
      backendLogs.dispose();
      frontendLogs.dispose();
      appLogs.dispose();
      release(taken);
      await dropDatabase(database);
    }
  });
});
