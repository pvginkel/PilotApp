/**
 * The test suite lock (tests/support/test-suite-lock.ts) as this run has it: taken in global setup by
 * a run on more than one worker, and by none on one. What the lock does is its unit tests'
 * (tests/support/test-suite-lock.test.ts). No browser and no backend: the plain test of
 * @playwright/test, so that the worker starts no services for it.
 */

import { spawnSync } from 'node:child_process';
import { expect, test } from '@playwright/test';
import { readHolderNote, testSuiteLockFile } from '../support/test-suite-lock';

function isLocked(file: string): boolean {
  return spawnSync('flock', ['--nonblock', file, 'true']).status !== 0;
}

test.describe('The test suite lock', () => {
  test('is held by this run, taken in its runner', { tag: '@harness' }, () => {
    const lockFile = testSuiteLockFile();
    test.skip(!lockFile, 'no lock outside KubeCoder');
    test.skip(test.info().config.workers <= 1, 'a run on one worker takes none');

    expect(isLocked(lockFile!)).toBe(true);
    const note = readHolderNote(lockFile!);
    expect(note.environment).toBe(process.env.KUBECODER_ENVIRONMENT_ID);
    // The workers are the runner's children.
    expect(note.pid).toBe(String(process.ppid));
  });

  test('is not taken by this run on one worker', { tag: '@harness' }, () => {
    const lockFile = testSuiteLockFile();
    test.skip(!lockFile, 'no lock outside KubeCoder');
    test.skip(test.info().config.workers > 1, 'a run on more than one worker takes it');

    // Another run may hold it, or have left its note: never this run's runner.
    const note = readHolderNote(lockFile!);
    expect(`${note.environment} ${note.pid}`).not.toBe(`${process.env.KUBECODER_ENVIRONMENT_ID} ${process.ppid}`);
  });
});
