/**
 * The selection of tests a gate runs: this suite's side of the two variables the run loop's driver
 * sets on a phase's gate and on every gate after the full test run (the backend's:
 * tests/support/select_tests.py). `DEV_CHANGED_FILES` names a file of the paths that changed, one a
 * line from the repository's root: the phase's, or those since the suite's last full green.
 * `DEV_NAMED_TESTS`, always set beside it, names one of the tests the phase named, empty after the
 * full test run: a name as the lists have it (listed-tests.ts), or as the output prints it, without
 * the frontend's folder.
 *
 * A selection is the named tests, whatever changed, and where a changed path is in the app's folder
 * three parts more: the changed specs, the specs that read a changed file or import a value from a
 * changed module of src/, and the core, the tests that carry the CORE tag. A change of another app's
 * or of the repository's own files selects nothing. In the app any other changed module, a helper, a
 * page object or a setting adds nothing to the core, since most of the suite runs through each. So a
 * red that a selection does not hold shows in the whole suite, which the run loop runs once a slice.
 * The core is one test a spec, its main path, over about two in three of the specs of the screens:
 * not the tag of a test that is slow or flakes.
 *
 * The run is else one like any other: on the test verb's four workers, so it takes the test suite lock
 * (D384), the detect-flakes mode on, `@slow` tests out, and the reds listed (listed-tests.ts). The
 * verb (.kubecoder/project.yaml) has `--pass-with-no-tests` for it, which only the command line can
 * say. A spec or a name the tree does not have is no error, since the same two files go to a run on the commit before the phase. The output names
 * it, and says last how many tests each part gave.
 * selected-tests.test.ts pins it.
 */

import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join, posix } from 'node:path';
import { fileURLToPath } from 'node:url';
import type { ReporterDescription } from '@playwright/test';
import type { FullConfig, Reporter, Suite, TestCase } from '@playwright/test/reporter';
import { APP, escaped, FRONTEND, isAnotherSuites, isUnderASuitesFolder, linesOf, nameOf, patternOf, SEPARATOR, TEST_DIR } from './listed-tests';

const CHANGED_FILES_VARIABLE = 'DEV_CHANGED_FILES';
const NAMED_TESTS_VARIABLE = 'DEV_NAMED_TESTS';

/** The tag of the tests that every selection runs. */
export const CORE = '@core';

// The app's modules, which the specs import by the alias `@/` too.
const SOURCE_DIR = 'src/';

/** The settings that the Playwright config takes. */
interface SelectedTests {
  /** The selection alone, or undefined in a run that is no selection. */
  grep: RegExp | undefined;
  /** Last of the reporters that print at the run's end, so that the counts are the last lines. */
  reporters: ReporterDescription[];
}

interface ReporterOptions {
  /** The specs among the changed paths, those that are gone too. */
  changedSpecs: string[];
  /** The specs that read a changed file, or import a value from a changed module. */
  readers: string[];
  /** The named tests of this suite, as they were given. */
  named: string[];
  /** Whether the core is in it: where a changed path is the app's. */
  core: boolean;
}

/** The settings by the two variables: Playwright's own where the run is no selection. */
export function selectedTests(): SelectedTests {
  const changedFiles = process.env[CHANGED_FILES_VARIABLE];
  if (!changedFiles) {
    return { grep: undefined, reporters: [] };
  }
  const options = partsOf(linesOf(changedFiles), linesOf(process.env[NAMED_TESTS_VARIABLE]!));
  return { grep: grepOf(options), reporters: [[fileURLToPath(import.meta.url), options]] };
}

/** What a selection has, by the changed paths and the named tests, `folder` being the frontend. */
export function partsOf(changed: string[], named: string[], folder: string = '.'): ReporterOptions {
  const isTheApps = changed.some(path => path.startsWith(APP));
  const paths = isTheApps ? changed : [];
  return {
    changedSpecs: paths.filter(isSpec).map(path => path.slice(FRONTEND.length)),
    readers: readersOf(paths.filter(path => !isSpec(path) && !isShared(path)), folder),
    named: named.filter(name => !isAnotherSuites(name) && !isUnderAnotherFolder(name)),
    core: isTheApps,
  };
}

function isSpec(path: string): boolean {
  return path.startsWith(FRONTEND + TEST_DIR) && path.endsWith('.spec.ts');
}

/** Whether a changed path is the suite's own support or its config, which select nothing. */
function isShared(path: string): boolean {
  return path.startsWith(FRONTEND + TEST_DIR) || path === `${FRONTEND}playwright.config.ts`;
}

/**
 * The specs that read one of these files, found by its name in their source: a text that is the
 * file's name, or that name with folders above it. A spec that lists folders also reads each file
 * below one it names. And those that import a value from one, a module of src/, as a setting a test
 * turns on.
 */
function readersOf(paths: string[], folder: string): string[] {
  const specs = readdirSync(join(folder, TEST_DIR), { recursive: true, encoding: 'utf8' })
    .filter(file => file.endsWith('.spec.ts'))
    .map(file => `${TEST_DIR}${file}`);
  const modules = new Set(paths.filter(path => path.startsWith(FRONTEND + SOURCE_DIR)).map(moduleOf));
  return specs.filter(spec => {
    const source = readFileSync(join(folder, spec), 'utf8');
    const lists = source.includes('readdir');
    return (
      paths.some(path => namesPath(source, path) || (lists && foldersOf(path).some(each => namesPath(source, each)))) ||
      (modules.size > 0 && valueImportsOf(spec, source).some(module => modules.has(module)))
    );
  });
}

/** A module's path as an import of it resolves: from the repository's root, with no extension or index. */
function moduleOf(path: string): string {
  return path.replace(/\.tsx?$/, '').replace(/\/index$/, '');
}

// An import's names and the module they come from. `import type`, and braces that hold types alone,
// bring no value.
const IMPORT = /^import (?!type )([^'"]*?) from (['"])(.+?)\2/gm;
const TYPES_ALONE = /^\{(?:\s*type [^,}]+,?)+\s*\}$/;

/** The modules a spec imports a value from, by the source's alias or by a relative path. */
function valueImportsOf(spec: string, source: string): string[] {
  return [...source.matchAll(IMPORT)]
    .filter(([, names]) => !TYPES_ALONE.test(names))
    .map(([, , , from]) => (from.startsWith('@/') ? SOURCE_DIR + from.slice(2) : posix.join(posix.dirname(spec), from)))
    .map(path => moduleOf(FRONTEND + path));
}

function foldersOf(path: string): string[] {
  const parts = path.split('/').slice(0, -1);
  return parts.map((_, index) => parts.slice(0, index + 1).join('/'));
}

function namesPath(source: string, path: string): boolean {
  // Few sources have the word, and only those are searched for the whole.
  if (!source.includes(posix.basename(path))) {
    return false;
  }
  const parts = path.split('/');
  const ends = parts.map((_, index) => escaped(parts.slice(index).join('/')));
  return new RegExp(`(['"\`])(?:\\.{1,2}/)*(?:${ends.join('|')})\\1`).test(source);
}

// What a name may have on it besides, as the output prints a test: before its path a mark and the
// project, behind the path the line and the column, and at its end the tags, the retry and the time,
// or the rule that fills up the heading of a failure and a line of the summary. The path is as the
// output prints it or as the lists have it, and `playwright test --list` prints it without its
// TEST_DIR.
const COPIED = new RegExp(`^(?:.*? )??(?:(?:${FRONTEND})?${TEST_DIR})?(\\S+\\.spec\\.ts)(?::\\d+)*(?= |$)(.*)$`);
const BEHIND = /(?: @\S+| \(retry #\d+\)| \([\d.]+[a-z]+\)| ─+)+$/;

/** Whether a name's path is in the folder of a suite that is not this one: a spec of another app's, for one. */
function isUnderAnotherFolder(name: string): boolean {
  const path = /^(?:.*? )??(\S+\.spec\.ts)/.exec(name)?.[1] ?? name;
  return isUnderASuitesFolder(path) && !path.startsWith(FRONTEND);
}

/** A name as the tests are found by: a path and what is behind it, or as it is where it has no path. */
function plain(name: string): string {
  return name.trim().replace(COPIED, `${TEST_DIR}$1$2`).replace(BEHIND, '');
}

/**
 * What finds the selection, `@slow` tests aside, and no test where it is empty. A name that stops at a
 * file or a describe stands for every test under it. The grep sees one space where a name has a
 * separator, so it takes a test whose title only begins with the words of a named one's too.
 */
export function grepOf({ changedSpecs, readers, named, core }: ReporterOptions): RegExp {
  const beginnings = [...changedSpecs, ...readers, ...named.map(plain)]
    .filter(name => name.startsWith(TEST_DIR))
    .map(patternOf);
  const patterns = [...(beginnings.length > 0 ? [`\\S* (?:${beginnings.join('|')})`] : []), ...(core ? [`.* ${CORE}`] : [])];
  return patterns.length > 0 ? new RegExp(`^(?!.*@slow)(?:${patterns.join('|')})(?= |$)`) : /(?!)/;
}

/** Says what a selection took by each of its parts, and what it did not find. */
export default class SelectedTestsReporter implements Reporter {
  private readonly options: ReporterOptions;
  private tests: TestCase[] = [];
  private broke = false;

  constructor(options: ReporterOptions) {
    this.options = options;
  }

  onBegin(_config: FullConfig, suite: Suite): void {
    this.tests = suite.allTests();
  }

  onError(): void {
    this.broke = true;
  }

  // After every reporter's onEnd, so that the lines follow the list reporter's summary.
  async onExit(): Promise<void> {
    // Where a spec does not load Playwright hands over no test at all, so none is known to be gone.
    if (this.broke && this.tests.length === 0) {
      return;
    }
    const { changedSpecs, readers, named, core } = this.options;
    const names = this.tests.map(test => plain(nameOf(test)));
    const under = (beginnings: string[]) =>
      names.filter(name => beginnings.some(each => `${name}${SEPARATOR}`.startsWith(`${each}${SEPARATOR}`))).length;
    console.log('');
    for (const spec of changedSpecs.filter(each => !existsSync(each))) {
      console.log(`  NOT FOUND ${FRONTEND}${spec} - a changed spec, not in this tree`);
    }
    for (const name of named.filter(each => under([plain(each)]) === 0)) {
      console.log(`  NOT FOUND ${name} - a named test, not in this tree`);
    }
    console.log(
      `  🎯 ${names.length} of Playwright's tests selected: changed specs ${under(changedSpecs)}, ` +
        `specs that read a changed file ${under(readers)}, named tests ${under(named.map(plain))}, ` +
        `core ${core ? this.tests.filter(test => test.tags.includes(CORE)).length : 0}.`
    );
  }

  printsToStdio(): boolean {
    return false;
  }
}
