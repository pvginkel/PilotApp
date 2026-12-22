/**
 * The two Go programs every worker runs (tests/support/code-proxy.ts): a run with either missing
 * says what builds them, and one refused its port, which another process took after it was picked,
 * takes no answer there for its own and starts on another. No browser and no worker's services: the
 * plain test of @playwright/test.
 */

import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import type { AddressInfo } from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { requireCodeProxyPrograms, startCodeProxy, startFakeEditor } from '../support/code-proxy';
import { createServiceLogCollector } from '../support/process/backend-logs';

test.describe('The editors’ proxy and the fake editor', () => {
  test('are named with what builds them where one is missing', async () => {
    const directory = await mkdtemp(join(tmpdir(), 'codeproxy-'));

    try {
      expect(() => requireCodeProxyPrograms(directory)).toThrow(
        `${directory} has no pilot-codeproxy and no fake-editor, which every Playwright worker runs. ` +
          "Build them from the repository's root: cexec go codeproxy/scripts/build.sh"
      );
      await writeFile(join(directory, 'pilot-codeproxy'), '');
      expect(() => requireCodeProxyPrograms(directory)).toThrow(`${directory} has no fake-editor, which`);
      await writeFile(join(directory, 'fake-editor'), '');
      requireCodeProxyPrograms(directory);
    } finally {
      await rm(directory, { recursive: true });
    }
  });

  test('start on another port where theirs is taken, the answer of what holds it no readiness of theirs', async () => {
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
