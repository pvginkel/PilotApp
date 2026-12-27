/**
 * App-owned services — what each Playwright worker runs beside its frontend and its backend
 * (tests/support/process/servers.ts), started before them and stopped after its frontend.
 * Modify this file to give the suite's workers services of the app's own.
 * This file is never overwritten by template updates.
 */

import { startCodeProxy, startFakeEditor } from './code-proxy';
import type { ServiceLogCollector } from './process/backend-logs';

/** A worker's own services, as the fixtures reach them (`_serviceManager.app`). */
export interface AppServices {
  /** Settings of the worker's frontend server. */
  readonly frontendEnv: NodeJS.ProcessEnv;
  /** Where the fake editor stands, which every environment's editor in the worker's fleet is. */
  readonly fakeEditorUrl: string;
  dispose(): Promise<void>;
}

/** The app's services of a worker whose backend is to serve at `backendUrl`: it does not yet. */
export async function startAppServices(options: {
  workerIndex: number;
  backendUrl: string;
  logs: ServiceLogCollector;
}): Promise<AppServices> {
  const fakeEditor = await startFakeEditor(options);
  const codeProxy = await startCodeProxy(options).catch(async (error: unknown) => {
    await fakeEditor.dispose();
    throw error;
  });
  return {
    frontendEnv: { CODE_PROXY_URL: codeProxy.url },
    fakeEditorUrl: fakeEditor.url,
    dispose: async () => {
      await codeProxy.dispose();
      await fakeEditor.dispose();
    },
  };
}
