/**
 * App-owned services — what each Playwright worker runs beside its frontend and its backend
 * (tests/support/process/servers.ts), started before them and stopped after its frontend.
 * Modify this file to give the suite's workers services of the app's own.
 * This file is never overwritten by template updates.
 */

import type { ServiceLogCollector } from './process/backend-logs';

/** A worker's own services, as the fixtures reach them (`_serviceManager.app`). */
export interface AppServices {
  /** Settings of the worker's frontend server. */
  readonly frontendEnv: NodeJS.ProcessEnv;
  dispose(): Promise<void>;
}

type StartAppServices = (options: {
  workerIndex: number;
  backendUrl: string;
  logs: ServiceLogCollector;
}) => Promise<AppServices>;

/** The app's services of a worker whose backend is to serve at `backendUrl`: it does not yet. */
export const startAppServices: StartAppServices = async () => ({ frontendEnv: {}, dispose: async () => {} });
