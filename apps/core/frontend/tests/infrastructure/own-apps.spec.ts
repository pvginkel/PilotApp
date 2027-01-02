/**
 * The build in test mode with the page's own list of the apps (`pnpm build:own-apps`, vite-apps-list.ts), which the
 * browser suite of an app of Pilot's serves beside its own servers: it has that app in its frame, and stands beside the
 * build that this suite is served from. The tests' tiny app answers as Projects here.
 */

import { execFileSync } from 'node:child_process';
import { resolve } from 'node:path';
import { expect, test } from '../support/fixtures';
import { createServiceLogCollector } from '../support/process/backend-logs';
import { getFrontendRepoRoot, HOSTNAME, startOnFreePort, startService, viteBoundLine } from '../support/process/service';

test('The build for an app’s suite has the page’s own apps, and leaves this suite’s as it is', { tag: '@harness' }, async ({ page, request, people, shell, apps, backendUrl, _serviceManager }) => {
  const root = getFrontendRepoRoot();
  execFileSync('pnpm', ['build:own-apps'], { cwd: root, stdio: 'ignore' });
  const { workerIndex } = test.info();
  const logs = createServiceLogCollector({ workerIndex, streamToConsole: false, attachmentName: 'own-apps.log', serviceLabel: 'own apps' });
  const own = await startOnFreePort(
    (port) =>
      startService({
        workerIndex,
        port,
        serviceLabel: 'own apps',
        scriptPath: resolve(root, 'node_modules/.bin/vite'),
        args: ['preview', '--host', HOSTNAME, '--port', String(port), '--strictPort'],
        logs,
        readinessPath: '/',
        boundLine: viteBoundLine(port),
        startupTimeoutMs: 60_000,
        streamLogs: false,
        env: { ...process.env, VITE_TEST_MODE: 'true', TEST_MODE_APPS: 'own', BACKEND_URL: backendUrl, APPS_URL: _serviceManager.app.tinySiteUrl },
      }),
    { refusal: (port) => `Port ${port} is already in use`, logs },
  );
  try {
    await people.signIn();
    await shell.open(`${own.url}/projects/moss`);
    await expect(apps.entries.getByRole('link')).toHaveCount(3);
    for (const name of ['Projects', 'Chat', 'Dashboard']) await expect(apps.entry(name)).toBeVisible();
    await expect(page.getByTestId('shell.frame.projects').contentFrame().getByTestId('tiny.address')).toHaveText('/projects/moss');
    expect(await (await request.get(`${own.url}/sw.js`)).text()).toContain('const OUTSIDE = ["/code/"]');
  } finally {
    await own.dispose();
    logs.dispose();
  }

  await shell.open('/harbour');
  await expect(apps.entry('Lighthouse')).toBeVisible();
});
