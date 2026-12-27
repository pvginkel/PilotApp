/**
 * The tests that went red, listed and run again alone: this suite's side of the two variables the run
 * loop's driver sets on a gate's `kc project test`, so that a red gate is measured on its failing
 * tests (Playwright's: tests/support/listed-tests.ts).
 *
 * - `DEV_FAILED_TESTS` names a file. A run that completes adds each test that went red in it, one
 *   name a line, and adds nothing where none did, but leaves the file there. A run that broke leaves
 *   the file as it found it, none where there was none, since what it could list is less than what
 *   is red.
 * - `DEV_RERUN_TESTS` names such a list. The run executes each listed test REPEATS times, one at a
 *   time, and no other. A listed test the tree does not have is skipped and named in the output, and
 *   a name of another suite, the root's own among them, is skipped without a word. One under no
 *   suite's folder is named too: passed over in silence, it would make a green run of nothing.
 *
 * A selection's two, `DEV_CHANGED_FILES` and `DEV_NAMED_TESTS`, change nothing here: the suite runs
 * whole at every gate. No run retries a test, so one that fails at all is red.
 *
 * A test's name is what the output prints: the path, every describe and the title,
 * `src/lib/links.test.ts > <describe> > <title>`, or `tests/support/listed-tests.test.ts > …` for one
 * of Playwright's tooling. In a list it has the frontend's folder from the repository's root before
 * it, since one list may hold the tests of every suite of every app. listed-tests.test.ts pins it all
 * on nested runs.
 */

import { appendFileSync, readFileSync } from 'node:fs';
import { configDefaults } from 'vitest/config';
import type { Reporter, TestCase, TestModule, TestUserConfig } from 'vitest/node';

/** How many times each listed test runs. Playwright's REPEATS, and the backend's. */
const REPEATS = 5;

/** The frontend, which the run is started in, from the repository's root: what a name begins with in a list. */
export const FRONTEND = 'apps/projects/frontend/';

const SEPARATOR = ' > ';

/** What the Vitest config takes. */
interface ListedTests {
  /** The files of the listed tests, or undefined in a run that is given no list. */
  files: string[] | undefined;
  settings: TestUserConfig;
}

/** The settings by the two variables: Vitest's own where neither is set. */
export function listedTests(): ListedTests {
  const { DEV_FAILED_TESTS: failedTests, DEV_RERUN_TESTS: list } = process.env;
  const names = list ? [...new Set(readFileSync(list, 'utf8').split('\n').filter(Boolean))] : [];
  const own = names.filter((name) => name.startsWith(FRONTEND)).map((name) => name.slice(FRONTEND.length));
  const listed = list ? own.filter(isUnitTest) : undefined;
  const ofNoSuite = names.filter((name) => !/^(?:apps\/[^/]+|scripts\/tests)\//.test(name));
  return {
    files: listed && [...new Set(listed.map((name) => name.split(SEPARATOR, 1)[0]))],
    settings: {
      ...((failedTests || listed) && { reporters: [...configDefaults.reporters, listing(failedTests, listed, ofNoSuite)] }),
      ...(listed && { testNamePattern: patternOf(listed), repeats: REPEATS - 1, maxWorkers: 1, passWithNoTests: true }),
    },
  };
}

/**
 * Whether a name of the frontend's is a test of this suite: one beside the app's code, or one of
 * Playwright's tooling's, which stand under `tests/` as the specs do.
 */
function isUnitTest(name: string): boolean {
  return /^(?:src\/[^\s:]+\.(?:test|spec)|tests\/[^\s:]+\.test)\.tsx? > /.test(name);
}

/** What finds the tests of these names, by what Vitest matches a pattern with: the name less its path. */
function patternOf(names: string[]): RegExp {
  const titles = names.map((name) => name.slice(name.indexOf(SEPARATOR) + SEPARATOR.length));
  return new RegExp(`^(?:${titles.map((title) => title.replace(/[\\^$.*+?()[\]{}|]/g, '\\$&')).join('|')})$`);
}

const nameOf = (test: TestCase): string => [test.module.relativeModuleId, test.fullName].join(SEPARATOR);

/** Whether a file has an error tied to none of its tests: it did not load, or a hook of it or of a describe failed. */
const broke = (module: TestModule): boolean =>
  [module, ...module.children.allSuites()].some((suite) => suite.errors().length > 0);

/**
 * Lists the run's reds in the file `failedTests`, and says which of the `listed` tests the tree does not
 * have, and which names are no suite's, `ofNoSuite`.
 */
function listing(failedTests: string | undefined, listed: string[] | undefined, ofNoSuite: string[]): Reporter {
  return {
    onTestRunEnd(modules, unhandledErrors, reason) {
      const tests = modules.flatMap((module) => [...module.children.allTests()]);
      if (failedTests && reason !== 'interrupted' && unhandledErrors.length === 0 && !modules.some(broke)) {
        const red = tests.filter((test) => test.result().state === 'failed');
        appendFileSync(failedTests, red.map((test) => `${FRONTEND}${nameOf(test)}\n`).join(''));
      }
      const found = new Set(tests.map(nameOf));
      for (const name of listed ?? []) {
        if (!found.has(name)) console.log(`SKIPPED ${FRONTEND}${name} - not in this tree`);
      }
      for (const name of ofNoSuite) console.log(`SKIPPED ${name} - under no suite's folder`);
    },
  };
}
