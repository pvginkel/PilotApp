/**
 * A test's clock: `stopClock()` stops the app's timers and its date, and they move by `advance()`
 * and `setDate()` alone. What waits for the test goes by the real time beside it: a locator's act, a
 * polled assertion, a frame and a transition.
 *
 * It is this suite's one way to fake the time, and not `vi.useFakeTimers()`, which lint refuses:
 * Vitest moves a clock it stopped itself, by 50 ms for every 50 that a click or a hover waits for the
 * browser, and by 50 at each look of a polled assertion that does not hold yet, so that a threshold
 * is passed by a test that only looked at it. Of a clock it did not stop it knows nothing.
 */

import { act } from 'react';
import { install } from '@sinonjs/fake-timers';
import { onTestFinished } from 'vitest';

let clock: ReturnType<typeof install> | undefined;

function stopped(): ReturnType<typeof install> {
  if (clock === undefined) throw new Error('The clock runs: stopClock() stops it');
  return clock;
}

/** Stops the clock at a time, this moment's unless given, until the test's end. */
export function stopClock(at: string | number | Date = new Date()): void {
  clock = install({
    now: new Date(at),
    toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'],
    // A timer set before the clock stopped is cleared as any other.
    shouldClearNativeTimers: true,
  });
  onTestFinished(() => {
    stopped().uninstall();
    clock = undefined;
  });
}

/**
 * Moves the clock on and draws what that changed, so that a thing that must not be there yet is seen
 * where it is.
 */
export async function advance(milliseconds: number): Promise<void> {
  // Where React looks for leave to act, which the mount takes back once it has drawn.
  const environment = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
  environment.IS_REACT_ACT_ENVIRONMENT = true;
  try {
    await act(async () => {
      stopped().tick(milliseconds);
    });
  } finally {
    environment.IS_REACT_ACT_ENVIRONMENT = false;
  }
}

/** Sets the date while no timer runs, as a phone's suspend does. */
export function setDate(at: string | number): void {
  stopped().setSystemTime(new Date(at));
}
