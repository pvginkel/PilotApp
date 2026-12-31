/**
 * App-owned services — what each Playwright worker runs beside its frontend and its backend
 * (tests/support/process/servers.ts), started before them and stopped after its frontend.
 * Modify this file to give the suite's workers services of the app's own.
 * This file is never overwritten by template updates.
 */

import type { ServiceLogCollector } from './process/backend-logs';
import { startTinySite } from './tiny-app';

/** A worker's own services, as the fixtures reach them (`_serviceManager.app`). */
export interface AppServices {
  /** Settings of the worker's frontend server. */
  readonly frontendEnv: NodeJS.ProcessEnv;
  /** Where the tiny app is told how each app answers, and what the harbour's backend does. */
  readonly tinySiteUrl: string;
  dispose(): Promise<void>;
}

type StartAppServices = (options: {
  workerIndex: number;
  backendUrl: string;
  logs: ServiceLogCollector;
}) => Promise<AppServices>;

/** The app's services of a worker whose backend is to serve at `backendUrl`: it does not yet. */
export const startAppServices: StartAppServices = async ({ workerIndex, backendUrl, logs }) => {
  const site = await startTinySite({ workerIndex, coreUrl: backendUrl, logs });
  return { frontendEnv: { APPS_URL: site.url }, tinySiteUrl: site.url, dispose: site.dispose };
};
