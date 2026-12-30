/**
 * What fails a browser test beside its assertions: a request, a stream or an image of a backend's, words
 * on `console.error`, React's warnings among them, an error no one caught and a refusal no one caught. None
 * is let pass, and there is no list of known ones.
 */

import { afterAll, afterEach } from 'vitest';

// What the page had before a test could replace it: the console's own words, for the setup's, and the
// clock, for the wait below.
export const { error: print } = console;
const { setTimeout: later } = window;

/** What fails the test that runs, each with the stack of where it arose. */
const faults: Error[] = [];

/** A fault told here, whose stack begins at what called `told`. */
function tell(message: string, told: (...args: never[]) => unknown): void {
  const fault = new Error(message);
  Error.captureStackTrace(fault, told);
  faults.push(fault);
}

/** The console's words: a `%s` of the first, as React's warnings have them, is the next one's place. */
function worded([first, ...rest]: unknown[]): string {
  const text = String(first).replace(/%[sdifoO]/g, (place) => (rest.length > 0 ? String(rest.shift()) : place));
  return [text, ...rest.map(String)].join(' ');
}

/** Tells an address of an API's, as the page asks it; the request goes out as it is. */
function asks(url: string, told: (...args: never[]) => unknown): void {
  const { pathname } = new URL(url, location.href);
  if (pathname.startsWith('/api/')) tell(`A unit test has no backend, and this one asked it: ${pathname}`, told);
}

/** Has the page tell what goes wrong on it. */
function listen(): void {
  console.error = function told(...given: unknown[]) {
    // While the page hears of an error no one caught, the words are Vitest's own on it, and the
    // listeners below have the error itself.
    if (window.event?.type === 'error' || window.event?.type === 'unhandledrejection') return;
    tell(`console.error: ${worded(given)}`, told);
  };

  const { fetch: request, EventSource: Stream } = window;
  // eslint-disable-next-line no-restricted-syntax -- it tells the call and passes it on
  window.fetch = function told(...args: Parameters<typeof fetch>) {
    asks(args[0] instanceof Request ? args[0].url : String(args[0]), told);
    return request(...args);
  };
  // eslint-disable-next-line no-restricted-syntax -- it tells the call and passes it on
  window.EventSource = class Told extends Stream {
    constructor(...args: ConstructorParameters<typeof EventSource>) {
      asks(String(args[0]), Told as never);
      super(...args);
    }
  };

  // With a listener of a test's own, Vitest leaves an error no one caught to it, where it would else
  // end the run red with every test of it green.
  window.addEventListener('error', (event) => {
    faults.push(event.error instanceof Error ? event.error : new Error(`Uncaught: ${event.message}`));
  });
  window.addEventListener('unhandledrejection', ({ reason }) => {
    faults.push(reason instanceof Error ? reason : new Error(`Unhandled rejection: ${String(reason)}`));
  });
  // An image that did not load, whose event goes no further than its element.
  document.addEventListener('error', ({ target }) => target instanceof HTMLImageElement && asks(target.src, asks), { capture: true });
}

/**
 * Fails on what was told, each its own error in Vitest's report. It waits two turns first: the page
 * tells of a refusal in a turn of its own, after the one that ends the test.
 */
async function throwFaults(): Promise<void> {
  await new Promise((done) => later(() => later(done)));
  const found = faults.splice(0);
  if (found.length > 0) throw new AggregateError(found);
}

/** Fails each test of the file on what goes wrong on its page. A suite's setup calls it, before the page draws. */
export function failOnFaults(): void {
  listen();
  afterEach(throwFaults);
  // A fault that came once the file's last test had ended is the file's.
  afterAll(throwFaults);
}
