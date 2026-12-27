/**
 * The two Go programs every worker runs (tests/support/code-proxy.ts): one refused its port, which
 * another process took after it was picked, takes no answer there for its own and starts on another.
 * No browser and no worker's services, but the programs themselves, which a run of this suite is given
 * built: the plain test of @playwright/test. That a run with either missing says what builds them is
 * tests/support/code-proxy.test.ts's.
 */

import { createServer } from 'node:http';
import type { AddressInfo } from 'node:net';
import { expect, test } from '@playwright/test';
import { startCodeProxy, startFakeEditor } from '../support/code-proxy';
import { createServiceLogCollector } from '../support/process/backend-logs';

test.describe('The editors’ proxy and the fake editor', () => {
  test('start on another port where theirs is taken, the answer of what holds it no readiness of theirs', { tag: '@harness' }, async () => {
    const { workerIndex } = test.info();
    // Another worker's on the port: it answers every request.
    const holder = createServer((_, response) => response.end('held'));
    await new Promise<void>(resolve => holder.listen(0, '127.0.0.1', resolve));
    const { port } = holder.address() as AddressInfo;
    const logs = createServiceLogCollector({ workerIndex, streamToConsole: false, attachmentName: 'app-services.log', serviceLabel: 'app-services' });
    const options = { workerIndex, logs, port };

    try {
      for (const start of [() => startFakeEditor(options), () => startCodeProxy({ ...options, backendUrl: 'http://127.0.0.1:9' })]) {
        const service = await start();
        try {
          expect(service.port).not.toBe(port);
          expect(await (await fetch(`${service.url}/healthz`)).text()).not.toBe('held');
        } finally {
          await service.dispose();
        }
      }
      expect(logs.getBufferedLines().filter(line => line.includes(`Port ${port} is taken; starting on another`))).toHaveLength(2);
    } finally {
      logs.dispose();
      holder.close();
    }
  });
});
