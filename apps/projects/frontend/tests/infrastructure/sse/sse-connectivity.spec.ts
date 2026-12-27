/**
 * The app's stream in a SharedWorker, which the URL parameter turns on in test mode: it connects and
 * delivers a version event (preview mode only). The same of a stream opened again after a refusal, on
 * the direct connection too, is sse-auth-recovery.spec.ts's.
 */
import { test, expect } from '../../support/fixtures';
import { makeUnique } from '../../support/helpers';
import { extractSseData, waitForSseEvent } from '../../support/helpers/test-events';

// Only a production build takes the SharedWorker path: under the Vite dev
// server shouldUseSharedWorker() is false, so this test would pass on the
// direct connection. Preview mode serves such a build, made with
// `VITE_TEST_MODE=true pnpm build`, and the root suite runner and the frontend
// test verb run the whole suite under it. Its @preview tag marks it.
const SHARED_WORKER_SKIP_REASON =
  'Needs PLAYWRIGHT_PREVIEW_MODE=true: the Vite dev server never uses the SharedWorker';
const sharedWorkerUnavailable = process.env.PLAYWRIGHT_PREVIEW_MODE !== 'true';

test.describe('SSE connectivity', () => {
  test('delivers version events via SharedWorker', { tag: ['@preview', '@build'] }, async ({
    page,
    frontendUrl,
    backendUrl,
    deploymentSse,
  }) => {
    test.skip(sharedWorkerUnavailable, SHARED_WORKER_SKIP_REASON);

    // Navigate with __sharedWorker parameter to enable SharedWorker path
    await page.goto(`${frontendUrl}?__sharedWorker`);

    await deploymentSse.resetRequestId();
    const connectionStatus = await deploymentSse.ensureConnected();

    await waitForSseEvent(page, {
      streamId: 'connection',
      phase: 'open',
      event: 'connected',
      timeoutMs: 15000,
    });

    const requestId = connectionStatus.requestId;
    expect(requestId).toBeTruthy();

    const versionLabel = makeUnique('sw-version');

    const response = await page.request.post(`${backendUrl}/api/testing/deployments/version`, {
      data: {
        request_id: requestId,
        version: versionLabel,
      },
    });
    expect(response.ok()).toBeTruthy();

    const versionEvent = await waitForSseEvent(page, {
      streamId: 'version',
      phase: 'message',
      event: 'version',
      matcher: event => {
        const payload = extractSseData<{ version?: string }>(event);
        return payload?.version === versionLabel;
      },
      timeoutMs: 15000,
    });

    const payload = extractSseData<{ version: string }>(versionEvent);
    expect(payload?.version).toBe(versionLabel);

    await deploymentSse.disconnect();
  });
});
