/**
 * What lint refuses in the library's code and in that of an app that takes it, for ESLint's
 * `no-restricted-globals`: an observer of sizes made beside `SizeObserver` of measure.ts, by its own name or
 * the window's. What it refuses in a test is testing/lint.js's. It is JavaScript, typed by lint.d.ts, since
 * ESLint's settings run in Node, which loads no TypeScript of a package.
 */

export const noOwnObservers = {
  globals: [
    {
      name: 'ResizeObserver',
      message: 'It takes the 0 by 0 of a page that is hidden for a size: measure by SizeObserver of pilot-ui, which passes over that.',
    },
  ],
  checkGlobalObject: true,
};
