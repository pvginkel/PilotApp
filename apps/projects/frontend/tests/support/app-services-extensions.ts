/**
 * App-owned services — what each Playwright worker runs beside its frontend and its backend
 * (tests/support/process/servers.ts), started before them and stopped after its frontend, and what it
 * has in front of that.
 * Modify this file to give the suite's workers services of the app's own.
 * This file is never overwritten by template updates.
 */

import { startCodeProxy, startFakeEditor } from './code-proxy';
import { PROJECTS_CLIENT, startCore } from './core';
import type { ServiceLogCollector } from './process/backend-logs';
import type { ServerHandle } from './process/service';
import { startShell } from './shell';

/** A worker's own services, as the fixtures reach them (`_serviceManager.app`). */
export interface AppServices {
  /** Settings of the worker's frontend server. */
  readonly frontendEnv: NodeJS.ProcessEnv;
  /** Settings of the worker's backend that only its services know. */
  readonly backendEnv: NodeJS.ProcessEnv;
  /** Where the fake editor stands, which every environment's editor in the worker's fleet is. */
  readonly fakeEditorUrl: string;
  /** Starts what stands in front of the worker's frontend, which serves at `frontendUrl`: the page's address is its. */
  startFront(frontendUrl: string): Promise<ServerHandle>;
  dispose(): Promise<void>;
}

/** The app's services of a worker whose backend is to serve at `backendUrl`: it does not yet. */
export async function startAppServices(options: {
  workerIndex: number;
  backendUrl: string;
  logs: ServiceLogCollector;
}): Promise<AppServices> {
  const running: ServerHandle[] = [];
  const dispose = async () => {
    for (const service of [...running].reverse()) await service.dispose();
  };
  const kept = async (starting: Promise<ServerHandle>) => {
    const service = await starting;
    running.push(service);
    return service;
  };

  try {
    const fakeEditor = await kept(startFakeEditor(options));
    const codeProxy = await kept(startCodeProxy(options));
    const core = await kept(startCore(options));
    return {
      frontendEnv: { CODE_PROXY_URL: codeProxy.url, CORE_URL: core.url },
      // With it the backend's sign-in is on, a token is good there that is good at the worker's Core, and
      // it follows that Core, whose Users its own seed has copies of.
      backendEnv: {
        CORE_URL: core.url,
        CORE_CLIENT_ID: PROJECTS_CLIENT.client_id,
        CORE_CLIENT_SECRET: PROJECTS_CLIENT.client_secret,
      },
      fakeEditorUrl: fakeEditor.url,
      startFront: (frontendUrl) => startShell({ workerIndex: options.workerIndex, logs: options.logs, coreUrl: core.url, appsUrl: frontendUrl }),
      dispose,
    };
  } catch (error) {
    await dispose();
    throw error;
  }
}
