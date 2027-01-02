/**
 * A worker's backend refused its port, which another process took after it was picked
 * (tests/support/process/servers.ts), takes no answer there for its own: its start fails, on an error
 * that carries what it wrote, and the worker's services start again on another, its frontend with
 * them. No browser and no worker's services: the plain test of @playwright/test, so that the worker
 * starts none for it, a backend here serving a clone of the run's seed of its own. So do a worker's
 * Core, which the app's services have (tests/support/core.ts), and the shell in front of its frontend
 * (tests/support/shell.ts) start on another. A frontend's start, which needs neither a database nor a
 * build, is tests/support/process/servers.test.ts's.
 */

import { createServer, type Server } from 'node:http';
import { expect, test } from '@playwright/test';
import { startCore } from '../support/core';
import { cloneSeed, databaseUrl, dropDatabase, queryDatabase, RUN_PREFIX_VARIABLE } from '../support/helpers/pg-admin';
import { createBackendLogCollector, createFrontendLogCollector, createServiceLogCollector } from '../support/process/backend-logs';
import { startBackend, startServices } from '../support/process/servers';
import { startShell } from '../support/shell';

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

// Another worker's service on the port: it answers every request, the readiness check included.
function holder() {
  return createServer((_, response) => response.end('held'));
}

// A database of the test's own, cloned from the run's seed as a worker's is.
function cloneOwn(): Promise<string> {
  return cloneSeed(process.env[RUN_PREFIX_VARIABLE]!, `start${test.info().parallelIndex}`);
}

test.describe('A backend refused its port', () => {
  test('fails, the answer of the server that holds it no readiness of its own', { tag: '@harness' }, async () => {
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

  test('starts again on another, its frontend and the app’s services with it, proxying to it', { tag: '@harness' }, async () => {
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
      const direct = await fetch(`${services.backend.url}/api/projects/testing/controller/readyz`);
      const proxied = await fetch(`${services.frontend.url}/api/projects/testing/controller/readyz`);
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

test.describe('A Core refused its port', () => {
  test('starts on another, on a database of its own that goes with it', { tag: '@harness' }, async () => {
    const taken = holder();
    const port = await listen(taken);
    const { workerIndex } = test.info();
    const logs = createServiceLogCollector({ workerIndex, streamToConsole: false, attachmentName: 'app-services.log', serviceLabel: 'app-services' });
    const databases = async () =>
      (
        await queryDatabase<{ datname: string }>('postgres', 'SELECT datname FROM pg_database WHERE starts_with(datname, $1)', [
          `${process.env[RUN_PREFIX_VARIABLE]!}_core_`,
        ])
      ).map(row => row.datname);

    try {
      const core = await startCore({ workerIndex, logs, port });
      const written = logs.getBufferedLines().join('\n');
      const database = /Core is on database (\w+)/.exec(written)?.[1];
      try {
        expect(written).toContain(`Port ${port} is taken; starting on another`);
        expect(core.port).not.toBe(port);
        expect(await databases()).toContain(database);
        const health = await fetch(`${core.url}/health/readyz`);
        expect(health.status, await health.text()).toBe(200);
      } finally {
        await core.dispose();
      }
      expect(await databases()).not.toContain(database);
    } finally {
      logs.dispose();
      taken.close();
    }
  });
});

test.describe('A shell refused its port', () => {
  test('starts on another', { tag: '@harness' }, async () => {
    const taken = holder();
    const port = await listen(taken);
    const { workerIndex } = test.info();
    const logs = createServiceLogCollector({ workerIndex, streamToConsole: false, attachmentName: 'app-services.log', serviceLabel: 'app-services' });

    try {
      // Nothing listens where its Core and the app would be.
      const shell = await startShell({ workerIndex, logs, coreUrl: 'http://127.0.0.1:9', appsUrl: 'http://127.0.0.1:9', port });
      try {
        expect(logs.getBufferedLines().join('\n')).toContain(`Port ${port} is taken; starting on another`);
        expect(shell.port).not.toBe(port);
        expect((await fetch(shell.url)).ok).toBe(true);
      } finally {
        await shell.dispose();
      }
    } finally {
      logs.dispose();
      taken.close();
    }
  });
});
