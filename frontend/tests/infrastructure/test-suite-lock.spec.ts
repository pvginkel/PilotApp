/**
 * The test suite lock (tests/support/test-suite-lock.ts): one Playwright run at a time across the
 * project's environments, taken in global setup by a run on more than one worker and gone with the
 * runner. A run that finds it held stops at once, unless it asked to wait. No browser and no backend:
 * the plain test of @playwright/test, so that the worker starts no services for it.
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
  heldLine,
  holdTestSuiteLock,
  type HolderNote,
  readHolderNote,
  testSuiteLockFile,
  TestSuiteLockHeld,
  WAIT_VARIABLE,
  waitingLine,
} from '../support/test-suite-lock';

const MODULE = resolve(dirname(fileURLToPath(import.meta.url)), '../support/test-suite-lock.ts');

// Invented holders, without the `started` the lock gives each as it takes it.
const FIRST: HolderNote = { environment: 'playwright-first', host: 'first-host', pid: '101' };
const SECOND: HolderNote = { environment: 'playwright-second', host: 'second-host', pid: '202' };
const THIRD: HolderNote = { environment: 'playwright-third', host: 'third-host', pid: '303' };

/** The run a holder's note names, less when it took the lock. */
function run(note: HolderNote): HolderNote {
  return Object.fromEntries(Object.entries(note).filter(([key]) => key !== 'started'));
}

function isLocked(file: string): boolean {
  return spawnSync('flock', ['--nonblock', file, 'true']).status !== 0;
}

/** Run `body` with the lines it logs collected, as a run that asked to wait for the lock. */
async function logOf(body: () => Promise<void>): Promise<string[]> {
  const lines: string[] = [];
  const log = console.log;
  const asked = process.env[WAIT_VARIABLE];
  console.log = (...args: unknown[]) => lines.push(args.join(' '));
  process.env[WAIT_VARIABLE] = '1';
  try {
    await body();
  } finally {
    console.log = log;
    if (asked === undefined) {
      delete process.env[WAIT_VARIABLE];
    } else {
      process.env[WAIT_VARIABLE] = asked;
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

  test('turns a second run away at once, and tells it whose run holds it', async () => {
    const first = await acquireTestSuiteLock(file, { wait: false, holder: FIRST });
    try {
      const heard: HolderNote[] = [];
      const error = await acquireTestSuiteLock(file, {
        wait: false,
        holder: SECOND,
        onWait: holder => heard.push(holder),
      }).then(
        () => null,
        (reason: unknown) => reason
      );

      expect(error).toBeInstanceOf(TestSuiteLockHeld);
      expect(run((error as TestSuiteLockHeld).holder)).toEqual(FIRST);
      expect(heard).toEqual([]);
      expect(run(readHolderNote(file))).toEqual(FIRST);
    } finally {
      first.release();
    }
  });

  test('goes to the next run once the holder lets it go', async () => {
    const first = await acquireTestSuiteLock(file, { wait: false, holder: FIRST });
    first.release();

    // The holder's `flock` child lets it go as it ends, a moment after the release.
    const second = await acquireTestSuiteLock(file, { wait: true, holder: SECOND });
    try {
      expect(run(readHolderNote(file))).toEqual(SECOND);
    } finally {
      second.release();
    }
  });

  test('keeps a run that asked waiting until the holder lets it go', async () => {
    const first = await acquireTestSuiteLock(file, { wait: false, holder: FIRST });
    const heard: HolderNote[] = [];
    let settled = false;
    const waiting = acquireTestSuiteLock(file, {
      wait: true,
      holder: SECOND,
      onWait: holder => heard.push(run(holder)),
    }).finally(() => {
      settled = true;
    });

    await expect.poll(() => heard, { timeout: 5000 }).toEqual([FIRST]);
    await new Promise(resolvePromise => setTimeout(resolvePromise, 1500));
    expect(settled).toBe(false);

    const released = new Date().getTime();
    first.release();
    const second = await waiting;
    try {
      const note = readHolderNote(file);
      expect(run(note)).toEqual(SECOND);
      // From when it got the lock, not from when it asked for it.
      expect(Date.parse(note.started)).toBeGreaterThanOrEqual(released);
    } finally {
      second.release();
    }
  });

  test('says again and again that it waits, and for whom', async () => {
    const first = await acquireTestSuiteLock(file, { wait: false, holder: FIRST });
    const heard: { holder: HolderNote; waitedMs: number }[] = [];
    const waiting = acquireTestSuiteLock(file, {
      wait: true,
      holder: SECOND,
      onWait: (holder, waitedMs) => heard.push({ holder: run(holder), waitedMs }),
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
      await lock.acquireTestSuiteLock(${JSON.stringify(file)}, { wait: false, holder: ${JSON.stringify(FIRST)} });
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

  test('says on taking it how long a run that asked waited for the holder', async () => {
    const first = await acquireTestSuiteLock(file, { wait: false, holder: FIRST });
    // Past the notice, so that the run says it waits before it holds.
    const release = setTimeout(() => first.release(), 1500);
    const lines = await logOf(async () => {
      (await holdTestSuiteLock(2, file))?.release();
    }).finally(() => clearTimeout(release));

    expect(lines).toHaveLength(2);
    expect(lines[0]).toMatch(/^⏳ Waiting for the test suite lock, held by the run in playwright-first, for /);
    const held = /^🔒 Holding the test suite lock after waiting (\d+) s \((.+)\)$/.exec(lines[1]);
    expect(held?.[2]).toBe(file);
    expect(Number(held?.[1])).toBeGreaterThanOrEqual(1);
  });

  test('stops a run that did not ask to wait, which runs nothing', async () => {
    const first = await acquireTestSuiteLock(file, { wait: false, holder: FIRST });
    try {
      // A runner of its own, as global setup takes the lock in it: Node strips the module's types.
      const script = `
        const lock = await import(${JSON.stringify(MODULE)});
        await lock.holdTestSuiteLock(2, ${JSON.stringify(file)});
        console.log('ran');
      `;
      for (const asked of [undefined, '', '0']) {
        const stopped = spawnSync(process.execPath, ['--input-type=module', '-e', script], {
          env: { ...process.env, [WAIT_VARIABLE]: asked },
          encoding: 'utf8',
        });

        expect(stopped.status).toBe(75);
        expect(stopped.stdout).toBe('');
        expect(stopped.stderr).toContain(heldLine(readHolderNote(file), file));
      }
    } finally {
      first.release();
    }
  });

  test('is not taken by a run on one worker, which starts at once while another run holds it', async () => {
    const first = await acquireTestSuiteLock(file, { wait: false, holder: FIRST });
    try {
      const asked = performance.now();
      const lines = await logOf(async () => {
        expect(await holdTestSuiteLock(1, file)).toBeNull();
      });

      // Under the notice's second: it never waited, and it says nothing of the lock.
      expect(performance.now() - asked).toBeLessThan(1000);
      expect(lines).toEqual([]);
      expect(run(readHolderNote(file))).toEqual(FIRST);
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
        'This run has waited 3 min 1 s. A targeted check takes no lock on one process ' +
        '(backend: no -n, not even -n 1; Playwright: --workers=1).'
    );
    expect(waitingLine({}, 1000)).toMatch(
      /^⏳ Waiting for the test suite lock, held by a run that left no note\. This run has waited 1 s\. /
    );
  });

  test('says that it is held in the words a backend run does', () => {
    // suite_lock.py's held_line.
    const holder: HolderNote = { environment: 'a-run', host: 'a-host', pid: '101' };
    expect(heldLine(holder, '/a/lock')).toBe(
      '⛔ The test suite lock is held by the run in a-run (pid 101 on a-host). ' +
        'A targeted check takes no lock on one process (backend: no -n, not even -n 1; ' +
        'Playwright: --workers=1). A full gate waits for it: kc project test, or the same command ' +
        'with TEST_SUITE_LOCK_WAIT=1 before its cexec. This run ran no test, so none failed (/a/lock). ' +
        'Exit code 75.'
    );
  });

  test('says for how long the holder has held it', () => {
    // suite_lock.py's describe_holder.
    const note = { ...FIRST, started: '2026-01-01T10:00:00.000Z' };
    expect(describeHolder(note, new Date('2026-01-01T10:12:00.000Z'))).toBe(
      'the run in playwright-first, for 12 min (pid 101 on first-host)'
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
