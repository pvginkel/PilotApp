/** A Core of a test's own beside the worker's, with a page of its own and a clone of the run's seed. */

import { test } from '@playwright/test';
import { cloneSeed, databaseUrl, dropDatabase, RUN_PREFIX_VARIABLE } from './helpers/pg-admin';
import { createBackendLogCollector, createFrontendLogCollector, createServiceLogCollector } from './process/backend-logs';
import { startServices } from './process/servers';

/**
 * Starts one that goes by the Keycloak which the worker's Core at `backendUrl` serves, so that a sign-in at the one
 * is good at the other: a browser gives both its cookies, which are the host's. `settings` are the environment's, beside
 * those that any Core of the suite's has.
 */
export async function startSecondCore(backendUrl: string, settings: Record<string, string> = {}): Promise<{ frontendUrl: string; dispose: () => Promise<void> }> {
  const { workerIndex, parallelIndex } = test.info();
  const log = { workerIndex, streamToConsole: false };
  const logs = [createBackendLogCollector(log), createFrontendLogCollector(log), createServiceLogCollector({ ...log, attachmentName: 'app-services.log', serviceLabel: 'app-services' })] as const;
  const [backendLogs, frontendLogs, appLogs] = logs;
  const database = await cloneSeed(process.env[RUN_PREFIX_VARIABLE]!, `second${parallelIndex}`);
  const cleanUp = async () => {
    for (const each of logs) each.dispose();
    await dropDatabase(database);
  };
  try {
    const { frontend, app, backend } = await startServices({
      workerIndex,
      backendLogs,
      frontendLogs,
      appLogs,
      databaseUrl: databaseUrl(database),
      streamBackendLogs: false,
      streamFrontendLogs: false,
      backendEnv: { ...settings, OIDC_ISSUER_URL: `${backendUrl}/api/core/testing/keycloak` },
    });
    return {
      frontendUrl: frontend.url,
      dispose: async () => {
        await frontend.dispose();
        await app.dispose();
        await backend.dispose();
        await cleanUp();
      },
    };
  } catch (error) {
    await cleanUp();
    throw error;
  }
}
