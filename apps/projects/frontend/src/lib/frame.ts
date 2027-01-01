/**
 * What the page has of Pilot's shell, in whose frame it stands (pilot-core-frame). `main.tsx` connects it and hands it in
 * here before anything of the app is drawn, so that whatever takes it has it at once. Nothing here waits for it: a unit
 * test's page is in a frame too, and would wait for a shell without an end. Such a test has none, and hands a part that
 * needs something of it that as a value.
 */

import type { Frame } from 'pilot-core-frame';

let connected: Frame | undefined;

export function handInFrame(frame: Frame): void {
  connected = frame;
}

export function frame(): Frame {
  if (connected === undefined) throw new Error("The page has no shell: main.tsx hands the app's frame in before anything is drawn");
  return connected;
}
