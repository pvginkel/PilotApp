/**
 * The two Go programs every Playwright worker runs (code-proxy.ts): a run with either missing says
 * what builds them. Their start on a port that is taken is tests/infrastructure/code-proxy.spec.ts's,
 * since it takes the programs themselves, which the run is given built.
 */

import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { describe, expect, onTestFinished, test } from 'vitest';
import { requireCodeProxyPrograms } from './code-proxy';

describe('The editors’ proxy and the fake editor', () => {
  test('are named with what builds them where one is missing', async () => {
    const directory = await mkdtemp(join(tmpdir(), 'codeproxy-'));
    onTestFinished(() => rm(directory, { recursive: true }));

    expect(() => requireCodeProxyPrograms(directory)).toThrow(
      `${directory} has no pilot-codeproxy and no fake-editor, which every Playwright worker runs. ` +
        "Build them from the repository's root: cexec go apps/projects/codeproxy/scripts/build.sh"
    );
    await writeFile(join(directory, 'pilot-codeproxy'), '');
    expect(() => requireCodeProxyPrograms(directory)).toThrow(`${directory} has no fake-editor, which`);
    await writeFile(join(directory, 'fake-editor'), '');
    requireCodeProxyPrograms(directory);
  });
});
