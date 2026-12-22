/**
 * The test suite lock (tests/support/test-suite-lock.ts): one Playwright run at a time across the
 * project's environments, taken in global setup by a run on more than one worker and gone with the
 * runner. No browser and no
 * backend: the plain test of @playwright/test, so that the worker starts no services for it.
 */

import { spawn, spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test } from '@playwright/test';
import {
  acquireTestSuiteLock,
  describeHolder,
  formatWait,
  holdTestSuiteLock,
  type HolderNote,
  readHolderNote,
  testSuiteLockFile,
  TestSuiteLockTimeout,
  waitingLine,
} from '../support/test-suite-lock';

const MODULE = resolve(dirname(fileURLToPath(import.meta.url)), '../support/test-suite-lock.ts');

// Invented holders.
const FIRST: HolderNote = { environment: 'playwright-first', host: 'first-host', pid: '101', started: '2026-01-01T10:00:00.000Z' };
const SECOND: HolderNote = { environment: 'playwright-second', host: 'second-host', pid: '202', started: '2026-01-01T10:20:00.000Z' };
const THIRD: HolderNote = { environment: 'playwright-third', host: 'third-host', pid: '303', started: '2026-01-01T10:10:00.000Z' };

function isLocked(file: string): boolean {
  return spawnSync('flock', ['--nonblock', file, 'true']).status !== 0;
}

/** Run `body` with the lines it logs collected, and no bound on the lock's wait. */
async function logOf(body: () => Promise<void>): Promise<string[]> {
  const lines: string[] = [];
  const log = console.log;
  const bound = process.env.PLAYWRIGHT_SUITE_LOCK_WAIT;
  console.log = (...args: unknown[]) => lines.push(args.join(' '));
  delete process.env.PLAYWRIGHT_SUITE_LOCK_WAIT;
  try {
    await body();
  } finally {
    console.log = log;
    if (bound !== undefined) {
      process.env.PLAYWRIGHT_SUITE_LOCK_WAIT = bound;
    }
  }
  return lines;
}

test.describe('The test suite lock', () => {
  let file: string;
  let dir: string;

  test.beforeEach(() => {
    dir = mkdtempSync(join(tmpdir(), 'test-suite-lock-'));
    file = join(dir, '.locks', 'test-suite.lock');
  });

  test.afterEach(() => {
    rmSync(dir, { recursive: true, force: true });
  });

  test('keeps a second run waiting, tells it whose run holds it, and lets it give up', async () => {
    const first = await acquireTestSuiteLock(file, { waitSeconds: 1, holder: FIRST });
    try {
      const heard: HolderNote[] = [];
      const error = await acquireTestSuiteLock(file, {
        waitSeconds: 2,
        holder: SECOND,
        onWait: holder => heard.push(holder),
      }).then(
        () => null,
        (reason: unknown) => reason
      );

      expect(error).toBeInstanceOf(TestSuiteLockTimeout);
      expect((error as TestSuiteLockTimeout).holder).toEqual(FIRST);
      expect(heard).toEqual([FIRST]);
      expect(describeHolder(FIRST, new Date('2026-01-01T10:12:00.000Z'))).toBe(
        'the run in playwright-first (pid 101 on first-host, running for 12 min)'
      );
    } finally {
      first.release();
    }
  });

  test('goes to the next run once the holder lets it go', async () => {
    const first = await acquireTestSuiteLock(file, { waitSeconds: 1, holder: FIRST });
    first.release();

    const second = await acquireTestSuiteLock(file, { waitSeconds: 5, holder: SECOND });
    try {
      expect(readHolderNote(file)).toEqual(SECOND);
    } finally {
      second.release();
    }
  });

  test('keeps a run with no bound waiting until the holder lets it go', async () => {
    const first = await acquireTestSuiteLock(file, { waitSeconds: 1, holder: FIRST });
    const heard: HolderNote[] = [];
    let settled = false;
    const waiting = acquireTestSuiteLock(file, {
      waitSeconds: null,
      holder: SECOND,
      onWait: holder => heard.push(holder),
    }).finally(() => {
      settled = true;
    });

    // Past the notice, and past what a bound of one second would have allowed.
    await expect.poll(() => heard, { timeout: 5000 }).toEqual([FIRST]);
    await new Promise(resolvePromise => setTimeout(resolvePromise, 1500));
    expect(settled).toBe(false);

    first.release();
    const second = await waiting;
    try {
      expect(readHolderNote(file)).toEqual(SECOND);
    } finally {
      second.release();
    }
  });

  test('says again and again that it waits, and for whom', async () => {
    const first = await acquireTestSuiteLock(file, { waitSeconds: 1, holder: FIRST });
    const heard: { holder: HolderNote; waitedMs: number }[] = [];
    const waiting = acquireTestSuiteLock(file, {
      waitSeconds: null,
      holder: SECOND,
      onWait: (holder, waitedMs) => heard.push({ holder, waitedMs }),
      repeatMs: 50,
    });

    await expect.poll(() => heard.length, { timeout: 5000 }).toBeGreaterThanOrEqual(3);
    expect(heard.slice(0, 3).map(({ holder }) => holder)).toEqual([FIRST, FIRST, FIRST]);
    // Another run's note, as one that took the lock meanwhile writes it.
    writeFileSync(file, Object.entries(THIRD).map(([key, value]) => `${key}: ${value}\n`).join(''));
    await expect.poll(() => heard.at(-1)?.holder, { timeout: 5000 }).toEqual(THIRD);

    first.release();
    (await waiting).release();
    const waits = heard.map(({ waitedMs }) => waitedMs);
    expect(waits[0]).toBeGreaterThanOrEqual(900);
    expect(waits).toEqual([...waits].sort((a, b) => a - b));
    // The lock is taken, so nothing says any more that the run waits.
    await new Promise(resolvePromise => setTimeout(resolvePromise, 200));
    expect(heard).toHaveLength(waits.length);
  });

  test('dies with a holder that is killed', async () => {
    // A runner of its own, holding the lock until it is killed: Node strips the module's types.
    const script = `
      const lock = await import(${JSON.stringify(MODULE)});
      await lock.acquireTestSuiteLock(${JSON.stringify(file)}, { waitSeconds: 5, holder: ${JSON.stringify(FIRST)} });
      console.log('held');
      setInterval(() => {}, 60_000);
    `;
    const holder = spawn(process.execPath, ['--input-type=module', '-e', script], { stdio: ['ignore', 'pipe', 'pipe'] });
    let stderr = '';
    holder.stderr.on('data', chunk => {
      stderr += chunk.toString();
    });
    try {
      await new Promise<void>((resolvePromise, rejectPromise) => {
        holder.stdout.once('data', () => resolvePromise());
        holder.once('exit', code =>
          rejectPromise(new Error(`the holder exited with code ${code} before it held the lock:\n${stderr}`))
        );
      });
      expect(isLocked(file)).toBe(true);
    } finally {
      holder.kill('SIGKILL');
    }

    await expect.poll(() => isLocked(file), { timeout: 5000 }).toBe(false);
  });

  test('says on taking it that the run waited none', async () => {
    const lines = await logOf(async () => {
      const lock = await holdTestSuiteLock(2, file);
      expect(isLocked(file)).toBe(true);
      lock?.release();
    });

    expect(lines).toEqual([`🔒 Holding the test suite lock after waiting 0 s (${file})`]);
  });

  test('says on taking it how long the run waited for the holder', async () => {
    const first = await acquireTestSuiteLock(file, { waitSeconds: 1, holder: FIRST });
    // Past the notice, so that the run says it waits before it holds.
    const release = setTimeout(() => first.release(), 1500);
    const lines = await logOf(async () => {
      (await holdTestSuiteLock(2, file))?.release();
    }).finally(() => clearTimeout(release));

    expect(lines).toHaveLength(2);
    expect(lines[0]).toMatch(/^⏳ Waiting for the test suite lock, held by the run in playwright-first /);
    const held = /^🔒 Holding the test suite lock after waiting (\d+) s \((.+)\)$/.exec(lines[1]);
    expect(held?.[2]).toBe(file);
    expect(Number(held?.[1])).toBeGreaterThanOrEqual(1);
  });

  test('is not taken by a run on one worker, which starts at once while another run holds it', async () => {
    const first = await acquireTestSuiteLock(file, { waitSeconds: 1, holder: FIRST });
    try {
      const asked = performance.now();
      const lines = await logOf(async () => {
        expect(await holdTestSuiteLock(1, file)).toBeNull();
      });

      // Under the notice's second: it never waited, and it says nothing of the lock.
      expect(performance.now() - asked).toBeLessThan(1000);
      expect(lines).toEqual([]);
      expect(readHolderNote(file)).toEqual(FIRST);
    } finally {
      first.release();
    }
  });

  test('words a wait as a backend run does', () => {
    // suite_lock.py's format_wait: whole seconds, minutes past 60 s.
    expect(formatWait(400)).toBe('0 s');
    expect(formatWait(59_900)).toBe('59 s');
    expect(formatWait(192_400)).toBe('3 min 12 s');
    expect(formatWait(3_600_000)).toBe('60 min 0 s');
  });

  test('says that it waits in the words a backend run does', () => {
    // suite_lock.py's waiting_line.
    const holder: HolderNote = { environment: 'a-run', host: 'a-host', pid: '101' };
    expect(waitingLine(holder, 181_200)).toBe(
      '⏳ Waiting for the test suite lock, held by the run in a-run (pid 101 on a-host). ' +
        'This run has waited 3 min 1 s. A targeted run on one worker takes no lock: ' +
        'the backend without -n, Playwright at --workers 1.'
    );
    expect(waitingLine({}, 1000, '2 min')).toMatch(
      /^⏳ Waiting up to 2 min for the test suite lock, held by a run that left no note\. This run has waited 1 s\. /
    );
  });

  test('is held by this run, taken in its runner', () => {
    const lockFile = testSuiteLockFile();
    test.skip(!lockFile, 'no lock outside KubeCoder');
    test.skip(test.info().config.workers <= 1, 'a run on one worker takes none');

    expect(isLocked(lockFile!)).toBe(true);
    const note = readHolderNote(lockFile!);
    expect(note.environment).toBe(process.env.KUBECODER_ENVIRONMENT_ID);
    // The workers are the runner's children.
    expect(note.pid).toBe(String(process.ppid));
  });

  test('is not taken by this run on one worker', () => {
    const lockFile = testSuiteLockFile();
    test.skip(!lockFile, 'no lock outside KubeCoder');
    test.skip(test.info().config.workers > 1, 'a run on more than one worker takes it');

    // Another run may hold it, or have left its note: never this run's runner.
    const note = readHolderNote(lockFile!);
    expect(`${note.environment} ${note.pid}`).not.toBe(`${process.env.KUBECODER_ENVIRONMENT_ID} ${process.ppid}`);
  });

  test('is taken only inside KubeCoder', () => {
    expect(testSuiteLockFile({})).toBeNull();
  });
});
