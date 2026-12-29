/**
 * The editors' proxy and the fake editor of `codeproxy/`, as a Playwright worker runs them: the
 * proxy looks an environment up on the worker's own fake controller, and the fake editor stands in
 * for the VS Code of any number of them, KubeCoder's gate in front. Both are Go, which the suite's
 * container has none of, so another builds them before the run (`codeproxy/scripts/build.sh`).
 */

import { existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { FAKE_CONTROLLER_TOKEN } from './backend-env-extensions';
import type { ServiceLogCollector } from './process/backend-logs';
import { getFrontendRepoRoot, startOnFreePort, startService, type ServerHandle } from './process/service';

/** Invented: the token the fake editor's gate admits, which a spec gives the fake controller with its address. */
export const FAKE_EDITOR_TOKEN = 'playwright-fake-editor-token';

const PROGRAMS = resolve(getFrontendRepoRoot(), '../codeproxy/bin');
const PROXY = 'pilot-codeproxy';
const FAKE_EDITOR = 'fake-editor';

const STARTUP_TIMEOUT_MS = 30_000;

/** Ends a run whose workers would have no proxy or fake editor to start, saying what builds them. */
export function requireCodeProxyPrograms(directory = PROGRAMS): void {
  const missing = [PROXY, FAKE_EDITOR].filter((name) => !existsSync(resolve(directory, name)));
  if (missing.length > 0) {
    throw new Error(
      `${directory} has no ${missing.join(' and no ')}, which every Playwright worker runs. ` +
        "Build them from the repository's root: cexec go apps/projects/codeproxy/scripts/build.sh"
    );
  }
}

interface ProgramOptions {
  workerIndex: number;
  logs: ServiceLogCollector;
  /** Its first port; a fresh pick when not given. */
  port?: number;
}

/** A program of `codeproxy/bin/` on a port of its own, with `env` alone: no setting of the runner's reaches it. */
function startProgram(
  name: string,
  { workerIndex, logs, port }: ProgramOptions,
  { env, readinessPath, boundLine }: { env: NodeJS.ProcessEnv; readinessPath: string; boundLine: (port: number) => string },
): Promise<ServerHandle> {
  const startOn = (port: number) =>
    startService({
      workerIndex,
      port,
      serviceLabel: name,
      scriptPath: resolve(PROGRAMS, name),
      args: [],
      env: { ...env, PORT: String(port) },
      logs,
      readinessPath,
      boundLine: boundLine(port),
      startupTimeoutMs: STARTUP_TIMEOUT_MS,
      streamLogs: false,
    });
  // Go's words on a port it cannot bind.
  return startOnFreePort(startOn, { refusal: (refused) => `:${refused}: bind: address already in use`, logs, port });
}

/** A fake editor, whose gate admits FAKE_EDITOR_TOKEN. */
export function startFakeEditor(options: ProgramOptions): Promise<ServerHandle> {
  return startProgram(FAKE_EDITOR, options, {
    env: { FAKE_EDITOR_TOKEN },
    readinessPath: '/fake/arrivals',
    boundLine: (port) => `the fake editor is at 127.0.0.1:${port}`,
  });
}

/**
 * The editors' proxy on the fake controller of the backend at `backendUrl`, which it asks nothing
 * until it is asked for an editor. Its check of the sign-in is off, as the backend's is, unless
 * `signIn` names the Keycloak that signs one.
 */
export function startCodeProxy(
  options: ProgramOptions & { backendUrl: string; signIn?: { issuerUrl: string; siteUrl: string } },
): Promise<ServerHandle> {
  const { backendUrl, signIn } = options;
  return startProgram(PROXY, options, {
    env: {
      CONTROLLER_URL: `${backendUrl}/api/projects/testing/controller`,
      CONTROLLER_TOKEN: FAKE_CONTROLLER_TOKEN,
      // Invented: the proxy's half of the key of a browser's extensions' secrets.
      EXTENSIONS_KEY_SECRET: 'playwright-extensions-key',
      ...(signIn === undefined
        ? { OIDC_ENABLED: 'false' }
        : { OIDC_ENABLED: 'true', OIDC_ISSUER_URL: signIn.issuerUrl, OIDC_CLIENT_ID: 'pilot-app', BASEURL: signIn.siteUrl }),
    },
    readinessPath: '/healthz',
    boundLine: (port) => `pilot-codeproxy is publishing the editors" controller=${backendUrl}/api/projects/testing/controller port=${port}`,
  });
}
