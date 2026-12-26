/**
 * A worker's service that fails to start (tests/support/process/servers.ts) says why: its error
 * carries what the service wrote, which the worker's failed fixture keeps nowhere else. A frontend
 * refused its port, which another process took after it was picked, starts on another. A backend
 * refused its port takes no answer there for its own, and starts again on another, its frontend
 * with it. No browser and no worker's services: the plain test of @playwright/test, so that the
 * worker starts none for it, a backend here serving a clone of the run's seed of its own.
 */

import { createServer as createHttpServer } from 'node:http';
import { createServer, type Server } from 'node:net';
import { expect, test } from '@playwright/test';
import { cloneSeed, databaseUrl, dropDatabase, RUN_PREFIX_VARIABLE } from '../support/helpers/pg-admin';
import { createBackendLogCollector, createFrontendLogCollector, createServiceLogCollector } from '../support/process/backend-logs';
import { startBackend, startFrontend, startServices } from '../support/process/servers';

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

test.describe('A service that fails to start', () => {
  test('says why: its exit and, below it, its own output, the dev server’s on a taken port', async () => {
    const taken = createServer();
    const port = await listen(taken);
    const logs = createFrontendLogCollector({ workerIndex: test.info().workerIndex, streamToConsole: false });

    try {
      await expect(
        startFrontend({ workerIndex: test.info().workerIndex, backendUrl: 'http://127.0.0.1:9', logs, port, strictPort: true })
      ).rejects.toThrow(
        new RegExp(
          String.raw`frontend\] process exited before ready \(code=1, signal=null\)\n` +
            String.raw`[\s\S]*\[stderr\] Port: ${port}\n` +
            String.raw`[\s\S]*\[stderr\] .*Port ${port} is already in use`
        )
      );
    } finally {
      logs.dispose();
      taken.close();
    }
  });
});

test.describe('A frontend refused its port', () => {
  test('starts on another', async () => {
    const taken = createServer();
    const port = await listen(taken);
    const logs = createFrontendLogCollector({ workerIndex: test.info().workerIndex, streamToConsole: false });
    let frontend: Awaited<ReturnType<typeof startFrontend>> | undefined;

    try {
      frontend = await startFrontend({ workerIndex: test.info().workerIndex, backendUrl: 'http://127.0.0.1:9', logs, port });

      expect(logs.getBufferedLines().join('\n')).toMatch(new RegExp(String.raw`\[stderr\] .*Port ${port} is already in use`));
      expect(frontend.port).not.toBe(port);
      expect(frontend.url).toBe(`http://127.0.0.1:${frontend.port}`);
      expect((await fetch(frontend.url)).ok).toBe(true);
    } finally {
      await frontend?.dispose();
      logs.dispose();
      taken.close();
    }
  });
});

// Another worker's backend on the port: it answers every request, the readiness check included.
function holder() {
  return createHttpServer((_, response) => response.end('held'));
}

// A database of the test's own, cloned from the run's seed as a worker's is.
function cloneOwn(): Promise<string> {
  return cloneSeed(process.env[RUN_PREFIX_VARIABLE]!, `start${test.info().parallelIndex}`);
}

test.describe('A backend refused its port', () => {
  test('fails, the answer of the server that holds it no readiness of its own', async () => {
    const taken = holder();
    const port = await listen(taken);
    const database = await cloneOwn();
    const logs = createBackendLogCollector({ workerIndex: test.info().workerIndex, streamToConsole: false });

    try {
      await expect(
        startBackend(test.info().workerIndex, { logs, databaseUrl: databaseUrl(database), port, frontendUrl: 'http://127.0.0.1:9' })
      ).rejects.toThrow(
        new RegExp(
          String.raw`backend\] process exited before ready \(code=1, signal=null\)\n` +
            String.raw`[\s\S]*\[stderr\] Port ${port} is in use by another program`
        )
      );
    } finally {
      logs.dispose();
      taken.close();
      await dropDatabase(database);
    }
  });

  test('starts again on another, its frontend and the app’s services with it, proxying to it', async () => {
    const taken = holder();
    const port = await listen(taken);
    const database = await cloneOwn();
    const backendLogs = createBackendLogCollector({ workerIndex: test.info().workerIndex, streamToConsole: false });
    const frontendLogs = createFrontendLogCollector({ workerIndex: test.info().workerIndex, streamToConsole: false });
    const appLogs = createServiceLogCollector({
      workerIndex: test.info().workerIndex,
      streamToConsole: false,
      attachmentName: 'app-services.log',
      serviceLabel: 'app-services',
    });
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
      const direct = await fetch(`${services.backend.url}/api/testing/controller/readyz`);
      const proxied = await fetch(`${services.frontend.url}/api/testing/controller/readyz`);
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
      taken.close();
      await dropDatabase(database);
    }
  });
});
