import { onTestFinished } from 'vitest';

/**
 * A promise its test settles: a write on its way, for as long as the test looks at the page. One
 * still held at the test's end is let go there: what waits for it on the page, as one press for all
 * of an app's writes, would hold those of the tests after it as well.
 */
export function held() {
  let resolve!: () => void;
  let reject!: (reason: Error) => void;
  const promise = new Promise<void>((yes, no) => {
    [resolve, reject] = [yes, no];
  });
  onTestFinished(() => resolve());
  return { promise, resolve, reject };
}
