/**
 * What a test calls its own: a key or an id that an app's module holds something under for as long as
 * the page lives, a choice not sent or a tab's scroll. It is the same all through a run of a test, and
 * another in the next, a gate's repeat of the same test on the same page among them.
 */

let run = 0;

/** Begins the run of a test (setup.browser.ts). */
export function nextRun(): void {
  run += 1;
}

export const own = (key: string): string => `${key}~${run}`;
