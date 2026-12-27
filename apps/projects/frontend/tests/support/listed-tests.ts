/**
 * The tests that went red, listed and run again alone: this suite's side of the two variables the run
 * loop's driver sets on a gate's `kc project test`, so that a red gate is measured on its failing
 * tests (the backend's: tests/support/failed_tests.py and rerun_tests.py).
 *
 * - `DEV_FAILED_TESTS` names a file. A run that completes adds each test that went red in it, one
 *   name a line, a test that passed only on a retry too. It adds nothing where none did, and leaves
 *   the file there. A run that broke leaves the file as it found it, none where there was none,
 *   since what it could list is less than what is red. Every statement of one `kc project test` is
 *   given the same file, so a run adds its lines to what another wrote.
 * - `DEV_RERUN_TESTS` names such a list. The run executes each listed test REPEATS times and no
 *   other. No test is retried, so that no red is hidden: the detect-flakes mode is off
 *   (detect-flakes.ts). A listed test the tree does not have is skipped and named in the output,
 *   since the driver runs the same list on the commit before the phase, and a name of the unit suite,
 *   under another folder of an app's or under that of the root's own suite is skipped without a word.
 *   Any other is no suite's, and is named too: passed over in silence, it would make a green run of
 *   nothing. The two settings that only the command line has are the test verb's
 *   (.kubecoder/project.yaml): one worker over its four, which takes no test suite lock, and
 *   `--pass-with-no-tests`.
 *
 * A test's name is what the output prints, less what moves: the path, every describe and the title,
 * `tests/shell/ask.spec.ts › <describe> › <title>`, with no project, line, column or tag. In a list
 * it has the frontend's folder from the repository's root before it, since one list may hold the
 * tests of every suite of every app. listed-tests.test.ts pins both.
 */

import { appendFileSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import type { ReporterDescription } from '@playwright/test';
import type { FullConfig, FullResult, Reporter, Suite, TestCase } from '@playwright/test/reporter';

const FAILED_TESTS_VARIABLE = 'DEV_FAILED_TESTS';
const RERUN_TESTS_VARIABLE = 'DEV_RERUN_TESTS';

/** How many times each listed test runs. rerun_tests.py's REPEATS. */
export const REPEATS = 5;

/** The app's folder, from the repository's root. */
export const APP = 'apps/projects/';

/** The frontend, which the run is started in, from the repository's root: what a name begins with in a list. */
export const FRONTEND = `${APP}frontend/`;

/** The config's testDir, which the output prints a path with and a grep sees it without. */
export const TEST_DIR = 'tests/';

/** What stands in a name between the path, the describes and the title. */
export const SEPARATOR = ' › ';

/** The settings that the Playwright config takes. */
interface ListedTests {
  /** The listed tests alone, or undefined in a run that is given no list. */
  grep: RegExp | undefined;
  repeatEach: number;
  reporters: ReporterDescription[];
}

interface ReporterOptions {
  /** The file the run's reds are listed in. */
  failedTests?: string;
  /** This suite's tests of the list the run executes. */
  listed?: string[];
  /** The names of that list that are no suite's. */
  ofNoSuite?: string[];
}

/** Whether the run executes a list of tests alone. */
export function rerunsListedTests(): boolean {
  return Boolean(process.env[RERUN_TESTS_VARIABLE]);
}

/** The settings by the two variables: Playwright's own where neither is set. */
export function listedTests(): ListedTests {
  const failedTests = process.env[FAILED_TESTS_VARIABLE] || undefined;
  const list = process.env[RERUN_TESTS_VARIABLE];
  const names = list ? linesOf(list) : [];
  const own = names.filter(name => name.startsWith(FRONTEND)).map(name => name.slice(FRONTEND.length));
  const listed = list ? own.filter(name => !isAnotherSuites(name)) : undefined;
  const options: ReporterOptions = { failedTests, listed, ofNoSuite: names.filter(name => !isUnderASuitesFolder(name)) };
  return {
    grep: listed && grepOf(listed),
    repeatEach: listed ? REPEATS : 1,
    reporters: failedTests || listed ? [[fileURLToPath(import.meta.url), options]] : [],
  };
}

/** The lines of a file the driver wrote, one name or path each. */
export function linesOf(file: string): string[] {
  return readFileSync(file, 'utf8')
    .split('\n')
    .filter(line => line !== '');
}

/** Whether a name begins with a folder that a suite is in: an app's, or that of the root's own suite. */
export function isUnderASuitesFolder(name: string): boolean {
  return /^(?:apps\/[^/]+|scripts\/tests)\//.test(name);
}

/**
 * Whether a name is a test of the backend's suite, `tests/api/test_items.py::TestList::test_one[a]`,
 * or of the unit suite, `src/lib/links.test.ts > <describe> > <title>`: by its path, which stands
 * before the first ` › ` of a name of this suite's.
 */
export function isAnotherSuites(name: string): boolean {
  return /^[^›]*\.(?:py(?:::|$)|test\.tsx?(?:[\s:]|$))/.test(name);
}

/** A test's name, which a list has behind the frontend's folder. */
export function nameOf(test: TestCase): string {
  // The root's empty title and the project's come first. The file is the spec's, where the test's
  // own location is a helper's for a test that one declares.
  const [, , file, ...titles] = test.titlePath();
  return [`${TEST_DIR}${file}`, ...titles].join(SEPARATOR);
}

const TAGS = '(?: @\\S+)*';

/** A text as a pattern that finds it alone. */
export function escaped(text: string): string {
  return text.replace(/[\\^$.*+?()[\]{}|]/g, '\\$&');
}

/**
 * What finds a name that begins with TEST_DIR, but for what a grep has before the file and behind the
 * title. Playwright matches a grep against the project, the file, the describes and the title, each
 * with its tags behind it, joined by single spaces. A title may hold a ` › ` of its own, so each one
 * in a name is either that or the space between two of them.
 */
export function patternOf(name: string): string {
  return name.slice(TEST_DIR.length).split(SEPARATOR).map(escaped).join(`(?:${SEPARATOR}|${TAGS} )`);
}

/** What finds the tests of these names and no other. */
function grepOf(names: string[]): RegExp {
  const patterns = names.filter(name => name.startsWith(TEST_DIR)).map(patternOf);
  return patterns.length > 0 ? new RegExp(`^\\S* (?:${patterns.join('|')})${TAGS}$`) : /(?!)/;
}

/** Lists the run's reds, and says which of the listed tests it was given the tree does not have, and which are no suite's. */
export default class ListedTestsReporter implements Reporter {
  private readonly failedTests: string | undefined;
  private readonly listed: string[] | undefined;
  private readonly ofNoSuite: string[];
  private tests: TestCase[] = [];
  private broke = false;

  constructor(options: ReporterOptions = {}) {
    this.failedTests = options.failedTests;
    this.listed = options.listed && [...new Set(options.listed)];
    this.ofNoSuite = [...new Set(options.ofNoSuite)];
  }

  onBegin(_config: FullConfig, suite: Suite): void {
    this.tests = suite.allTests();
  }

  // An error Playwright ties to no test: a spec that does not load, a setup that failed, a worker's
  // teardown.
  onError(): void {
    this.broke = true;
  }

  onEnd(result: FullResult): void {
    if (!this.failedTests || this.broke || !['passed', 'failed'].includes(result.status)) {
      return;
    }
    const red = this.tests.filter(test => ['unexpected', 'flaky'].includes(test.outcome()));
    appendFileSync(this.failedTests, [...new Set(red.map(nameOf))].map(name => `${FRONTEND}${name}\n`).join(''));
  }

  // After every reporter's onEnd, so that the lines follow the list reporter's summary.
  async onExit(): Promise<void> {
    // Where a spec does not load Playwright hands over no test at all, so none is known to be gone.
    if (!this.listed || (this.broke && this.tests.length === 0)) {
      return;
    }
    const found = new Set(this.tests.map(nameOf));
    const gone = this.listed.filter(name => !found.has(name));
    console.log('');
    for (const name of gone) {
      console.log(`  SKIPPED ${FRONTEND}${name} - not in this tree`);
    }
    for (const name of this.ofNoSuite) {
      console.log(`  SKIPPED ${name} - under no suite's folder`);
    }
    console.log(
      `  🔂 ${this.listed.length - gone.length} of Playwright's ${this.listed.length} listed tests ran, ` +
        `${REPEATS} times each and never retried.`
    );
  }

  printsToStdio(): boolean {
    return false;
  }
}
