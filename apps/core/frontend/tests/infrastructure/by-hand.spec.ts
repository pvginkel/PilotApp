/**
 * The one command that starts the shell with a Core and the tiny app for a session that wants to look at them
 * (tests/support/by-hand.ts): it stands, and leaves nothing behind as it is interrupted. The plain test of
 * @playwright/test, so that the worker starts no services of its own for it.
 */

import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
import { expect, test } from '@playwright/test';
import { getFrontendRepoRoot } from '../support/process/service';

test('pnpm by-hand’s script stands the shell up with a Core and the tiny app, until it is interrupted', { tag: '@harness' }, async ({ request }) => {
  const child = spawn(process.execPath, ['scripts/by-hand.js'], { cwd: getFrontendRepoRoot(), stdio: ['ignore', 'pipe', 'inherit'] });
  const ended = new Promise<number | null>((resolve) => child.once('exit', resolve));
  let said = '';
  const url = await new Promise<string>((resolve, reject) => {
    void ended.then(() => reject(new Error(`It ended before it stood:\n${said}`)));
    createInterface({ input: child.stdout }).on('line', (line) => {
      said += `${line}\n`;
      const [, at] = /The shell is at (\S+),/.exec(line) ?? [];
      if (at !== undefined) resolve(at);
    });
  });
  try {
    expect(await (await request.get(`${url}/harbour`)).text()).toContain('<div id="root">');
    expect(await (await request.get(`${url}/ui/harbour/`)).text()).toContain('/ui/harbour/assets/page.js');
    // Nobody is signed in.
    expect((await request.get(`${url}/api/core/ui/people/self`)).status()).toBe(401);
  } finally {
    child.kill('SIGINT');
    expect(await ended).toBe(0);
  }
  expect(said).toContain('Dropped the Playwright databases');
});
