/**
 * The test suite lock: one Playwright run at a time across the project's KubeCoder environments.
 * Every environment runs on one 8-core node, and two suites at four workers each saturate it:
 * their tests fail on timeouts and every session on the node lags (P-221). A run on one worker,
 * `--workers 1` as a targeted run is, takes none, as a backend run on one process takes none: one
 * worker is no such load, and the wait for a full run was most of a one-spec run's time (P-538).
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

// A run waits for the lock without a bound unless PLAYWRIGHT_SUITE_LOCK_WAIT sets one: its caller's
// own timeout bounds it, an agent's command and the run loop's gate an hour each. Under
// `kc project test`, a run that gave up would read as a red suite, since kc exits 1 for any
// statement that failed.
const DEFAULT_WAIT_SECONDS = null;

// How long a run takes the lock before it says that it waits.
const WAIT_NOTICE_MS = 1000;

// How often a run that still waits says so again.
const WAIT_REPEAT_MS = 30_000;

// The exit code of a run that gave up waiting: EX_TEMPFAIL, try again later.
const LOCK_TIMEOUT_EXIT_CODE = 75;

// flock's exit code when its wait runs out, told apart from flock's own failures.
const FLOCK_TIMEOUT_CODE = 75;

/** The `key: value` lines the holder writes into the lock's file. */
export type HolderNote = Record<string, string>;

interface HeldLock {
  /** Let the lock go before the runner ends: what the runner's end does. */
  release(): void;
}

export class TestSuiteLockTimeout extends Error {
  readonly holder: HolderNote;

  constructor(holder: HolderNote) {
    super('Gave up waiting for the test suite lock');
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
 * Take the lock on `file`, waiting at most `waitSeconds`, or without a bound when it is null, and
 * write `holder` into it once taken. `onWait` hears the holder's note and the milliseconds waited
 * if the lock is not taken at once, and again every `repeatMs` until the wait ends. Rejects with
 * TestSuiteLockTimeout when the wait runs out.
 */
export async function acquireTestSuiteLock(
  file: string,
  options: {
    waitSeconds: number | null;
    holder: HolderNote;
    onWait?: (holder: HolderNote, waitedMs: number) => void;
    repeatMs?: number;
  }
): Promise<HeldLock> {
  mkdirSync(dirname(file), { recursive: true });
  const asked = performance.now();
  const wait =
    options.waitSeconds === null
      ? []
      : options.waitSeconds > 0
        ? ['--wait', String(options.waitSeconds)]
        : ['--nonblock'];
  const child = spawn(
    'flock',
    [...wait, '--conflict-exit-code', String(FLOCK_TIMEOUT_CODE), file, 'sh', '-c', 'echo locked && exec cat'],
    { stdio: ['pipe', 'pipe', 'inherit'] }
  );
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
      if (code === FLOCK_TIMEOUT_CODE) {
        rejectPromise(new TestSuiteLockTimeout(readHolderNote(file)));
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
        Object.entries(options.holder)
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
 * Take the test suite lock for this run, in the runner's process (global setup), hold it until
 * the runner ends, and say that the run waits every WAIT_REPEAT_MS, and on taking it how long it
 * waited. `workers` is the run's resolved count; a run on one worker takes none and says nothing.
 * PLAYWRIGHT_SUITE_LOCK_WAIT bounds the wait in seconds; a run that gives up ends here with
 * LOCK_TIMEOUT_EXIT_CODE, having run nothing. `file` is the lock's file, null where none is taken;
 * a test hands it one of its own.
 */
export async function holdTestSuiteLock(
  workers: number,
  file: string | null = testSuiteLockFile()
): Promise<HeldLock | null> {
  if (!file || workers <= 1) {
    return null;
  }

  const configured = Number(process.env.PLAYWRIGHT_SUITE_LOCK_WAIT);
  const waitSeconds = process.env.PLAYWRIGHT_SUITE_LOCK_WAIT && Number.isFinite(configured)
    ? configured
    : DEFAULT_WAIT_SECONDS;
  // Only a bounded wait gives up.
  const limit = waitSeconds === null ? '' : formatSeconds(waitSeconds);

  const asked = performance.now();
  let lock: HeldLock;
  try {
    // The run's setup never releases it: the runner's end lets it go.
    lock = await acquireTestSuiteLock(file, {
      waitSeconds,
      holder: {
        environment: process.env.KUBECODER_ENVIRONMENT_ID ?? '',
        host: hostname(),
        pid: String(process.pid),
        started: new Date().toISOString(),
      },
      onWait: (holder, waitedMs) => console.log(waitingLine(holder, waitedMs, limit)),
    });
  } catch (error) {
    if (!(error instanceof TestSuiteLockTimeout)) {
      throw error;
    }
    console.error(
      `⛔ Gave up after ${limit} waiting for the test suite lock, held by ` +
        `${describeHolder(error.holder)}. No test ran, so none failed: run the suite again once ` +
        `that run is done (${file}). Exit code ${LOCK_TIMEOUT_EXIT_CODE}.`
    );
    process.exit(LOCK_TIMEOUT_EXIT_CODE);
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
 * What a run says while it waits, in suite_lock.py's waiting_line words. `limit` is the bound of a
 * wait that has one.
 */
export function waitingLine(holder: HolderNote, waitedMs: number, limit = ''): string {
  return (
    `⏳ Waiting${limit && ` up to ${limit}`} for the test suite lock, held by ${describeHolder(holder)}. ` +
    `This run has waited ${formatWait(waitedMs)}. A targeted run on one worker takes no lock: ` +
    'the backend without -n, Playwright at --workers 1.'
  );
}

export function describeHolder(holder: HolderNote, now: Date = new Date()): string {
  if (!holder.environment) {
    return 'a run that left no note';
  }
  const started = Date.parse(holder.started ?? '');
  const minutes = Number.isNaN(started) ? null : Math.max(0, Math.round((now.getTime() - started) / 60_000));
  const since = minutes === null ? '' : `, running for ${minutes} min`;
  return `the run in ${holder.environment} (pid ${holder.pid ?? '?'} on ${holder.host ?? '?'}${since})`;
}

function formatSeconds(seconds: number): string {
  return seconds > 0 && seconds % 60 === 0 ? `${seconds / 60} min` : `${seconds} s`;
}
