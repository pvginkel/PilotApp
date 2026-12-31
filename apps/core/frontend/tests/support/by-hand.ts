/**
 * The shell for a session that wants to look at it (`pnpm by-hand`), as a worker of the browser suite has it: with
 * a Core of its own, on a database of its own, and with the tests' tiny app in its frames. Whoever fills in the form
 * of its sign-in is who they say, and needs the role `editor`. It stands until it is interrupted.
 */

import type { FullConfig } from '@playwright/test';
import globalSetup from './global-setup';
import globalTeardown from './global-teardown';
import { cloneSeed, databaseUrl, RUN_PREFIX_VARIABLE } from './helpers/pg-admin';
import { createServiceLogCollector } from './process/backend-logs';
import { startServices } from './process/servers';

export async function standByHand(): Promise<void> {
  // Nothing of the suite's setup reads the config of a run.
  await globalSetup({} as FullConfig);
  const log = (serviceLabel: string) => createServiceLogCollector({ workerIndex: 0, streamToConsole: false, attachmentName: '', serviceLabel });
  const { frontend, app, backend } = await startServices({
    workerIndex: 0,
    backendLogs: log('backend'),
    frontendLogs: log('frontend'),
    appLogs: log('app-services'),
    databaseUrl: databaseUrl(await cloneSeed(process.env[RUN_PREFIX_VARIABLE]!, 'by_hand')),
    streamBackendLogs: true,
    streamFrontendLogs: true,
  });
  const stop = async () => {
    for (const service of [frontend, app, backend]) await service.dispose();
    await globalTeardown();
    process.exit();
  };
  for (const signal of ['SIGINT', 'SIGTERM'] as const) {
    // In place of a worker's way to stop, which waits for nothing.
    process.removeAllListeners(signal);
    process.once(signal, () => void stop());
  }
  console.log(`\nThe shell is at ${frontend.url}, and what its apps do wrong is told at ${app.tinySiteUrl} (tiny_site.py). Ctrl+C stops it.\n`);
}
