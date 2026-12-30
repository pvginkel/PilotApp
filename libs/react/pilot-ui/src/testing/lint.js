/**
 * What the lint of a unit suite refuses in a test and in what its tests share, for ESLint's
 * `no-restricted-syntax`: a stand-in for a module or for the backend, and a clock that something else than
 * the test moves. faults.ts holds the line on the backend as a test runs. It is JavaScript, typed by
 * lint.d.ts, as settings.js is.
 */

const NO_BACKEND =
  'A unit test has no backend and fakes none: give the presentational part its props and callbacks, or prove it in a Playwright spec.';

export const noStandIns = [
  {
    // No module is replaced: what a component reads for itself is split from it.
    selector: "CallExpression[callee.object.name='vi'][callee.property.name=/^(mock|doMock|stubGlobal)$/]",
    message: `No vi.mock(), vi.doMock() or vi.stubGlobal(). ${NO_BACKEND}`,
  },
  {
    // Vitest runs a clock of its own on while a locator acts and a polled assertion looks again.
    selector: "CallExpression[callee.object.name='vi'][callee.property.name=/^(useFakeTimers|useRealTimers|setSystemTime|advanceTimers)/]",
    message: "A test stops its clock with stopClock() of pilot-ui's testing/clock.ts, which nothing moves but the test.",
  },
  {
    // vi.spyOn(window, 'fetch') and Object.defineProperty(window, 'fetch', …) alike.
    selector: 'CallExpression > Literal[value=/^(fetch|EventSource)$/]',
    message: NO_BACKEND,
  },
  {
    selector:
      'AssignmentExpression > MemberExpression.left:matches([property.name=/^(fetch|EventSource)$/], [property.value=/^(fetch|EventSource)$/])',
    message: NO_BACKEND,
  },
];
