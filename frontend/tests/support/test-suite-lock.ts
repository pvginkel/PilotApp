/**
 * The test suite lock: one Playwright run at a time across the project's KubeCoder environments.
 * Every environment runs on one 8-core node, and two suites at four workers each saturate it:
 * their tests fail on timeouts and every session on the node lags (P-221). A run on one worker,
 * `--workers 1` as a targeted run is, takes none, as a backend run on one process takes none: for a
 * few minutes one worker is no such load, and the wait for a full run was most of a one-spec run's
 * time (P-538). A run expected to take more than about 5 minutes is a load on one worker too, so it
 * is given the suite's four and takes the lock (D384). A run that finds the lock held runs nothing
 * and stops at once, unless it asked to wait.
 *
 * The lock is a flock on a file in the spec repo, whose checkout every environment of the project
 * mounts from one directory on that node: one kernel, so the flock reaches across their pods.
 * Node has no flock(2), so a `flock` child holds it, running `cat` on a pipe from the runner.
 * However the runner ends, the kernel closes its end of the pipe, `cat` reads the end of its
 * input, and the lock goes with it.
 */

import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import type { Socket } from 'node:net';
import { hostname } from 'node:os';
import { dirname, join } from 'node:path';

// The spec repo's checkout, at this path in every environment of the project. Never relative to
// this checkout: a run-slice phase runs the suite in a worktree under /work/scratch.
const SPEC_REPO = '/work/PilotAppSpecs';

// The spec repo's git ignores /.locks/.
const LOCK_FILE = join(SPEC_REPO, '.locks', 'test-suite.lock');

// Set to `1`, it asks a run to wait for the lock, in both suites. Every gate sets it, one that runs a
// selection of the suite as much as one that runs it whole: the `test` verbs of
// .kubecoder/project.yaml, and the direct runs of docs/suites.md. `cexec` hands its caller's
// variables on, so it stands before the `cexec` of a command.
export const WAIT_VARIABLE = 'TEST_SUITE_LOCK_WAIT';

// How long a run has waited when it first says so.
const WAIT_NOTICE_MS = 1000;

// How often a run that still waits says so again.
const WAIT_REPEAT_MS = 30_000;

// The exit code of a run that found the lock held: EX_TEMPFAIL, try again later, a backend run's too.
const LOCK_HELD_EXIT_CODE = 75;

// flock's exit code when another holds the lock, told apart from flock's own failures.
const FLOCK_CONFLICT_CODE = 75;

// The run that takes no lock, in both suites' words. A backend run takes it at `-n 1` too, where
// xdist distributes.
const TARGETED_CHECK =
  'A targeted check takes no lock on one process (backend: no -n, not even -n 1; Playwright: --workers=1).';

/** The `key: value` lines the holder writes into the lock's file. */
export type HolderNote = Record<string, string>;

interface HeldLock {
  /** Let the lock go before the runner ends: what the runner's end does. */
  release(): void;
}

export class TestSuiteLockHeld extends Error {
  readonly holder: HolderNote;

  constructor(holder: HolderNote) {
    super('Another run holds the test suite lock');
    this.holder = holder;
  }
}

/** The lock's file, or null where no lock is taken: outside KubeCoder, as in CI, or beside no spec repo. */
export function testSuiteLockFile(env: NodeJS.ProcessEnv = process.env): string | null {
  if (!env.KUBECODER_ENVIRONMENT_ID || !existsSync(SPEC_REPO)) {
    return null;
  }
  return LOCK_FILE;
}

export function readHolderNote(file: string): HolderNote {
  let text = '';
  try {
    text = readFileSync(file, 'utf8');
  } catch {
    // No file yet: no holder has written one.
  }
  const note: HolderNote = {};
  for (const line of text.split('\n')) {
    const separator = line.indexOf(': ');
    if (separator > 0) {
      note[line.slice(0, separator)] = line.slice(separator + 2);
    }
  }
  return note;
}

/**
 * Take the lock on `file` and write `holder` into it, with the moment it was taken as its `started`.
 * Where another run holds it, reject with TestSuiteLockHeld at once, or, with `wait`, wait for it
 * without a bound: `onWait` then hears the holder's note and the milliseconds waited after
 * WAIT_NOTICE_MS, and again every `repeatMs` until the wait ends.
 */
export async function acquireTestSuiteLock(
  file: string,
  options: {
    wait: boolean;
    holder: HolderNote;
    onWait?: (holder: HolderNote, waitedMs: number) => void;
    repeatMs?: number;
  }
): Promise<HeldLock> {
  mkdirSync(dirname(file), { recursive: true });
  const asked = performance.now();
  const nonblock = options.wait ? [] : ['--nonblock', '--conflict-exit-code', String(FLOCK_CONFLICT_CODE)];
  const child = spawn('flock', [...nonblock, file, 'sh', '-c', 'echo locked && exec cat'], {
    stdio: ['pipe', 'pipe', 'inherit'],
  });
  const stdin = child.stdin as Socket;
  const stdout = child.stdout as Socket;

  return await new Promise<HeldLock>((resolvePromise, rejectPromise) => {
    const sayWaiting = () => {
      notice = setTimeout(sayWaiting, options.repeatMs ?? WAIT_REPEAT_MS);
      options.onWait?.(readHolderNote(file), performance.now() - asked);
    };
    let notice = setTimeout(sayWaiting, WAIT_NOTICE_MS);

    const onExit = (code: number | null) => {
      clearTimeout(notice);
      if (!options.wait && code === FLOCK_CONFLICT_CODE) {
        rejectPromise(new TestSuiteLockHeld(readHolderNote(file)));
      } else {
        rejectPromise(new Error(`flock exited with code ${code ?? 'null'} before it took the test suite lock`));
      }
    };
    child.once('exit', onExit);
    child.once('error', error => {
      clearTimeout(notice);
      rejectPromise(error);
    });

    stdout.once('data', () => {
      clearTimeout(notice);
      child.off('exit', onExit);
      writeFileSync(
        file,
        Object.entries({ ...options.holder, started: new Date().toISOString() })
          .map(([key, value]) => `${key}: ${value}\n`)
          .join('')
      );
      // The held lock never keeps the runner alive: the runner's end is what lets it go.
      child.unref();
      stdin.unref();
      stdout.unref();
      resolvePromise({ release: () => stdin.end() });
    });
  });
}

/**
 * Take the test suite lock for this run, in the runner's process (global setup), and hold it until
 * the runner ends. `workers` is the run's resolved count; a run on one worker takes none and says
 * nothing. Where another run holds the lock, this one ends here with LOCK_HELD_EXIT_CODE, having run
 * nothing, unless WAIT_VARIABLE asks it to wait. A run that waits says so every WAIT_REPEAT_MS, and
 * each run says on taking the lock how long it waited. `file` is the lock's file, null where none is
 * taken; a test hands it one of its own.
 */
export async function holdTestSuiteLock(
  workers: number,
  file: string | null = testSuiteLockFile()
): Promise<HeldLock | null> {
  if (!file || workers <= 1) {
    return null;
  }

  const asked = performance.now();
  let lock: HeldLock;
  try {
    // The run's setup never releases it: the runner's end lets it go.
    lock = await acquireTestSuiteLock(file, {
      wait: process.env[WAIT_VARIABLE] === '1',
      holder: {
        environment: process.env.KUBECODER_ENVIRONMENT_ID ?? '',
        host: hostname(),
        pid: String(process.pid),
      },
      onWait: (holder, waitedMs) => console.log(waitingLine(holder, waitedMs)),
    });
  } catch (error) {
    if (!(error instanceof TestSuiteLockHeld)) {
      throw error;
    }
    console.error(heldLine(error.holder, file));
    process.exit(LOCK_HELD_EXIT_CODE);
  }
  // The wait, 0 s included, so that a run's time splits into the wait for the lock and the run.
  console.log(`🔒 Holding the test suite lock after waiting ${formatWait(performance.now() - asked)} (${file})`);
  return lock;
}

/** A wait in whole seconds, in suite_lock.py's format_wait words. */
export function formatWait(milliseconds: number): string {
  const seconds = Math.max(0, Math.floor(milliseconds / 1000));
  const minutes = Math.floor(seconds / 60);
  return minutes > 0 ? `${minutes} min ${seconds % 60} s` : `${seconds} s`;
}

/**
 * What a run says that found the lock held and stops, in suite_lock.py's held_line words: the small
 * run first, which needs no lock.
 */
export function heldLine(holder: HolderNote, file: string): string {
  return (
    `⛔ The test suite lock is held by ${describeHolder(holder)}. ${TARGETED_CHECK} ` +
    'A full gate waits for it: kc project test, or the same command with ' +
    `${WAIT_VARIABLE}=1 before its cexec. This run ran no test, so none failed (${file}). ` +
    `Exit code ${LOCK_HELD_EXIT_CODE}.`
  );
}

/** What a run says while it waits, in suite_lock.py's waiting_line words. */
export function waitingLine(holder: HolderNote, waitedMs: number): string {
  return (
    `⏳ Waiting for the test suite lock, held by ${describeHolder(holder)}. ` +
    `This run has waited ${formatWait(waitedMs)}. ${TARGETED_CHECK}`
  );
}

/** The run that holds the lock and for how long it has, in suite_lock.py's describe_holder words. */
export function describeHolder(holder: HolderNote, now: Date = new Date()): string {
  if (!holder.environment) {
    return 'a run that left no note';
  }
  const started = Date.parse(holder.started ?? '');
  const minutes = Number.isNaN(started) ? null : Math.max(0, Math.round((now.getTime() - started) / 60_000));
  const held = minutes === null ? '' : `, for ${minutes} min`;
  return `the run in ${holder.environment}${held} (pid ${holder.pid ?? '?'} on ${holder.host ?? '?'})`;
}
