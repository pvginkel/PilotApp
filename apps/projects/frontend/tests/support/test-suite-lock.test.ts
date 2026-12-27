/**
 * The test suite lock (test-suite-lock.ts): one Playwright run at a time across the project's
 * environments, taken in global setup by a run on more than one worker and gone with the runner. A
 * run that finds it held stops at once, unless it asked to wait. Each lock here is a real one, on a
 * file of the test's own, and the time a run waits is the stopped clock's. That a run of the suite
 * takes the project's own is tests/infrastructure/test-suite-lock.spec.ts's, a run being what takes it.
 */

import { execFile, spawn, spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { install } from '@sinonjs/fake-timers';
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';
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
} from './test-suite-lock';

const MODULE = join(import.meta.dirname, 'test-suite-lock.ts');

const HOUR = 3_600_000;

// What a process outside this one does, which a loaded node may be long about.
const REAL_WAIT = { timeout: 60_000 };

// Invented holders, without the `started` the lock gives each as it takes it.
const FIRST: HolderNote = { environment: 'playwright-first', host: 'first-host', pid: '101' };
const SECOND: HolderNote = { environment: 'playwright-second', host: 'second-host', pid: '202' };
const THIRD: HolderNote = { environment: 'playwright-third', host: 'third-host', pid: '303' };

/** The run a holder's note names, less when it took the lock. */
function run(note: HolderNote): HolderNote {
  return Object.fromEntries(Object.entries(note).filter(([key]) => key !== 'started'));
}

/** Writes a holder's note as it stands, with no time from which a process outside counts by the real clock. */
function leaveNote(file: string, note: HolderNote): void {
  writeFileSync(file, Object.entries(note).map(([key, value]) => `${key}: ${value}\n`).join(''));
}

function isLocked(file: string): boolean {
  return spawnSync('flock', ['--nonblock', file, 'true']).status !== 0;
}

/** Runs a script in a Node process of its own, as a runner is one: Node strips the module's types. */
function runner(script: string, env: NodeJS.ProcessEnv): Promise<{ status: unknown; stdout: string; stderr: string }> {
  return new Promise((done) => {
    execFile(process.execPath, ['--input-type=module', '-e', script], { env: { ...process.env, ...env } }, (error, stdout, stderr) =>
      done({ status: error ? error.code : 0, stdout, stderr }),
    );
  });
}

describe('The test suite lock', () => {
  let file: string;
  let dir: string;
  let clock: ReturnType<typeof install>;

  beforeEach(() => {
    dir = mkdtempSync(join(tmpdir(), 'test-suite-lock-'));
    file = join(dir, '.locks', 'test-suite.lock');
    // The lock's own clock, and no other's: an expect.poll() and a process outside go by the real time.
    clock = install({ toFake: ['setTimeout', 'clearTimeout', 'Date', 'performance'] });
  });

  afterEach(() => {
    clock.uninstall();
    vi.unstubAllEnvs();
    rmSync(dir, { recursive: true, force: true });
  });

  /** What the runs of this process log, as runs that asked to wait for the lock. */
  function logged(): string[] {
    const lines: string[] = [];
    vi.spyOn(console, 'log').mockImplementation((...args) => void lines.push(args.join(' ')));
    vi.stubEnv(WAIT_VARIABLE, '1');
    return lines;
  }

  test('turns a second run away at once, and tells it whose run holds it', async () => {
    const first = await acquireTestSuiteLock(file, { wait: false, holder: FIRST });
    try {
      const heard: HolderNote[] = [];
      const error = await acquireTestSuiteLock(file, {
        wait: false,
        holder: SECOND,
        onWait: (holder) => heard.push(holder),
      }).then(
        () => null,
        (reason: unknown) => reason,
      );

      expect(error).toBeInstanceOf(TestSuiteLockHeld);
      expect(run((error as TestSuiteLockHeld).holder)).toEqual(FIRST);
      // Nor does it say later that it waits.
      clock.tick(HOUR);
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
    let settled = false;
    const waiting = acquireTestSuiteLock(file, { wait: true, holder: SECOND }).finally(() => {
      settled = true;
    });

    // No wait is too long, and a run that asks after it and does not wait is turned away before it is let in.
    clock.tick(HOUR);
    await expect(acquireTestSuiteLock(file, { wait: false, holder: THIRD })).rejects.toThrow(TestSuiteLockHeld);
    expect(settled).toBe(false);
    expect(run(readHolderNote(file))).toEqual(FIRST);

    const released = new Date().getTime();
    first.release();
    const second = await waiting;
    try {
      const note = readHolderNote(file);
      expect(run(note)).toEqual(SECOND);
      // From when it got the lock, not from when it asked for it.
      expect(Date.parse(note.started)).toBe(released);
    } finally {
      second.release();
    }
  });

  test('says after a second that a run waits, and for whom, and again every 30 s until it holds', async () => {
    const first = await acquireTestSuiteLock(file, { wait: false, holder: FIRST });
    const heard: { holder: HolderNote; waitedMs: number }[] = [];
    const waiting = acquireTestSuiteLock(file, {
      wait: true,
      holder: SECOND,
      onWait: (holder, waitedMs) => heard.push({ holder: run(holder), waitedMs }),
    });

    clock.tick(999);
    expect(heard).toEqual([]);
    clock.tick(1);
    expect(heard).toEqual([{ holder: FIRST, waitedMs: 1000 }]);
    clock.tick(29_999);
    expect(heard).toHaveLength(1);
    clock.tick(1);
    expect(heard.slice(1)).toEqual([{ holder: FIRST, waitedMs: 31_000 }]);
    // Another run's note, as one that took the lock meanwhile writes it.
    leaveNote(file, THIRD);
    clock.tick(30_000);
    expect(heard.slice(2)).toEqual([{ holder: THIRD, waitedMs: 61_000 }]);

    first.release();
    (await waiting).release();
    // The lock is taken, so nothing says any more that the run waits.
    clock.tick(HOUR);
    expect(heard).toHaveLength(3);
  });

  test('dies with a holder that is killed', async () => {
    // A runner of its own, holding the lock until it is killed.
    const script = `
      const lock = await import(${JSON.stringify(MODULE)});
      await lock.acquireTestSuiteLock(${JSON.stringify(file)}, { wait: false, holder: ${JSON.stringify(FIRST)} });
      console.log('held');
      setInterval(() => {}, 60_000);
    `;
    const holder = spawn(process.execPath, ['--input-type=module', '-e', script], { stdio: ['ignore', 'pipe', 'pipe'] });
    let stderr = '';
    holder.stderr.on('data', (chunk) => {
      stderr += chunk.toString();
    });
    try {
      await new Promise<void>((held, failed) => {
        holder.stdout.once('data', () => held());
        holder.once('exit', (code) => failed(new Error(`the holder exited with code ${code} before it held the lock:\n${stderr}`)));
      });
      expect(isLocked(file)).toBe(true);
    } finally {
      holder.kill('SIGKILL');
    }

    await expect.poll(() => isLocked(file), REAL_WAIT).toBe(false);
  });

  test('says on taking it that the run waited none', async () => {
    const lines = logged();

    const lock = await holdTestSuiteLock(2, file);

    expect(isLocked(file)).toBe(true);
    lock?.release();
    expect(lines).toEqual([`🔒 Holding the test suite lock after waiting 0 s (${file})`]);
  });

  test('says on taking it how long a run that asked waited for the holder', async () => {
    const first = await acquireTestSuiteLock(file, { wait: false, holder: FIRST });
    const lines = logged();

    const waiting = holdTestSuiteLock(2, file);
    // Past the notice, so that the run says it waits before it holds.
    clock.tick(21_400);
    first.release();
    (await waiting)?.release();

    expect(lines).toEqual([
      expect.stringMatching(/^⏳ Waiting for the test suite lock, held by the run in playwright-first, for 0 min /),
      `🔒 Holding the test suite lock after waiting 21 s (${file})`,
    ]);
  });

  test('stops a run that did not ask to wait, which runs nothing', async () => {
    const first = await acquireTestSuiteLock(file, { wait: false, holder: FIRST });
    leaveNote(file, FIRST);
    try {
      // A runner of its own each, as global setup takes the lock in it.
      const script = `
        const lock = await import(${JSON.stringify(MODULE)});
        await lock.holdTestSuiteLock(2, ${JSON.stringify(file)});
        console.log('ran');
      `;
      const runs = await Promise.all([{}, { [WAIT_VARIABLE]: '' }, { [WAIT_VARIABLE]: '0' }].map((asked) => runner(script, asked)));

      for (const stopped of runs) {
        expect(stopped).toEqual({ status: 75, stdout: '', stderr: `${heldLine(FIRST, file)}\n` });
      }
    } finally {
      first.release();
    }
  });

  test('is not taken by a run on one worker, which starts at once while another run holds it', async () => {
    const first = await acquireTestSuiteLock(file, { wait: false, holder: FIRST });
    try {
      const lines = logged();

      // One that asked for it would wait here for as long as the test runs.
      expect(await holdTestSuiteLock(1, file)).toBeNull();

      clock.tick(HOUR);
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
        '(backend: no -n, not even -n 1; Playwright: --workers=1).',
    );
    expect(waitingLine({}, 1000)).toMatch(
      /^⏳ Waiting for the test suite lock, held by a run that left no note\. This run has waited 1 s\. /,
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
        'Exit code 75.',
    );
  });

  test('says for how long the holder has held it', () => {
    // suite_lock.py's describe_holder.
    const note = { ...FIRST, started: '2026-01-01T10:00:00.000Z' };
    expect(describeHolder(note, new Date('2026-01-01T10:12:00.000Z'))).toBe(
      'the run in playwright-first, for 12 min (pid 101 on first-host)',
    );
  });

  test('is taken only inside KubeCoder', () => {
    expect(testSuiteLockFile({})).toBeNull();
  });
});
