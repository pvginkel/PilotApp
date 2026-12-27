/**
 * The two variables of a red gate's measurement (listed-tests.ts): a run lists the tests that went
 * red in it where DEV_FAILED_TESTS names a file, and executes the tests of such a list alone where
 * DEV_RERUN_TESTS names one. Pinned on nested runs of invented tests, in Node and side by side.
 */

import { execFile } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { describe, expect, test, type TestContext } from 'vitest';
import { FRONTEND as LISTED_UNDER } from './listed-tests';

const FRONTEND = join(import.meta.dirname, '../..');

const CONFIG = `
import { defineConfig } from 'vitest/config';
import { listedTests } from ${JSON.stringify(join(import.meta.dirname, 'listed-tests'))};

const { files, settings } = listedTests();

export default defineConfig({
  cacheDir: '.vite',
  test: { include: files ?? ['{src,tests}/**/*.test.ts'], setupFiles: './ran.ts', ...settings },
});
`;

// Writes down each test as it runs, a repeat too.
const RAN = `
import { appendFileSync } from 'node:fs';
import { beforeEach } from 'vitest';

beforeEach(({ task }) => appendFileSync('ran.txt', task.fullName + '\\n'));
`;

const REDS = `
import { describe, expect, test } from 'vitest';

const fails = () => expect('this').toBe('that');

test('fails', fails);

let runs = 0;
test('passes after its first run', () => {
  expect(++runs).toBeGreaterThan(1);
});

describe('Asking', () => {
  test('fails', fails);

  describe('a question', () => {
    test('shows a > b', fails);
    test('fails on ^.*(a|b)+$', fails);
  });
});
`;

// Each a name that a red one's words are found in, or the other way round.
const GREENS = `
import { describe, test } from 'vitest';

test('passes', () => {});

test('passes too', () => {});

describe('Asking', () => {
  test('passes', () => {});
});
`;

// One of Playwright's tooling, beside a spec, which is none of this suite's.
const TOOLING = `
import { expect, test } from 'vitest';

test('fails', () => expect('this').toBe('that'));
`;

const HOOK = `
import { afterAll, describe, test } from 'vitest';

describe('Asking', () => {
  afterAll(() => {
    throw new Error('The end is broken');
  });

  test('passes', () => {});
});
`;

const UNCAUGHT = `
import { test } from 'vitest';

test('passes', async () => {
  setTimeout(() => {
    throw new Error('No one catches this');
  });
  await new Promise((done) => setTimeout(done, 100));
});
`;

const RED_NAMES = [
  'src/reds.test.ts > fails',
  'src/reds.test.ts > passes after its first run',
  'src/reds.test.ts > Asking > fails',
  'src/reds.test.ts > Asking > a question > shows a > b',
  'src/reds.test.ts > Asking > a question > fails on ^.*(a|b)+$',
  'tests/support/tooling.test.ts > fails',
];
const PASSES = 'src/shell/greens.test.ts > passes';

/** These names of this suite's as a list has them. */
const inList = (names: string[]): string[] => names.map((name) => `apps/projects/frontend/${name}`);

const PYTESTS = 'apps/projects/backend/tests/api/test_items.py::TestList::test_shows[src/a.test.ts > b]';
// Playwright's, another app's of a test that this one has too, and the root's.
const OTHER_SUITES = [
  PYTESTS,
  'apps/projects/frontend/tests/shell/ask.spec.ts › Asking › reads tests/support/a.test.ts > b',
  `apps/core/frontend/${PASSES}`,
  'scripts/tests/test_a_script.py::test_shows[src/a.test.ts > b]',
];
// One as the output prints it, which a list does not have, one with half a folder, and one beside the root's suite.
const OF_NO_SUITE = ['src/shell/greens.test.ts > passes too', 'frontend/src/shell/greens.test.ts > passes', 'scripts/test_a.py::test_passes'];

/** The test's own tree of invented tests, whose runs list their reds in `failed-tests.txt`. */
function invented({ onTestFinished }: TestContext, more: Record<string, string> = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'unit-runs-'));
  onTestFinished(() => rmSync(dir, { recursive: true }));
  symlinkSync(join(FRONTEND, 'node_modules'), join(dir, 'node_modules'));
  const files = {
    'package.json': '{ "type": "module" }',
    'vitest.config.ts': CONFIG,
    'ran.ts': RAN,
    'src/reds.test.ts': REDS,
    'src/shell/greens.test.ts': GREENS,
    'tests/support/tooling.test.ts': TOOLING,
    ...more,
  };
  for (const [name, text] of Object.entries(files)) {
    mkdirSync(dirname(join(dir, name)), { recursive: true });
    writeFileSync(join(dir, name), text);
  }
  const failedTests = join(dir, 'failed-tests.txt');
  const linesOf = (file: string) => (existsSync(file) ? readFileSync(file, 'utf8').split('\n').slice(0, -1) : null);

  async function run(args: string[], env: Record<string, string> = {}) {
    // None of this run's variables, nor the driver's.
    const { PATH = '', HOME = '' } = process.env;
    const { status, output } = await new Promise<{ status: number; output: string }>((done) => {
      execFile(
        process.execPath,
        [join(FRONTEND, 'node_modules/vitest/vitest.mjs'), 'run', ...args],
        { cwd: dir, env: { PATH, HOME, NO_COLOR: '1', DEV_FAILED_TESTS: failedTests, ...env } },
        (error, stdout, stderr) => done({ status: typeof error?.code === 'number' ? error.code : error ? -1 : 0, output: stdout + stderr }),
      );
    });
    return { status, output, ran: linesOf(join(dir, 'ran.txt')) ?? [], listed: linesOf(failedTests) };
  }

  /** Runs a list of tests, as the unit suite's `test:` statement does. */
  function rerun(names: string[]) {
    const list = join(dir, 'rerun-tests.txt');
    writeFileSync(list, names.map((name) => `${name}\n`).join(''));
    return run([], { DEV_RERUN_TESTS: list });
  }

  return { failedTests, run, rerun };
}

// Each run is a second alone, and a node loaded by other environments stretches it.
describe.concurrent('The tests that went red', { timeout: 60_000 }, () => {
  test('are listed once each, beside what another statement wrote', async (context) => {
    const tree = invented(context);
    writeFileSync(tree.failedTests, `${PYTESTS}\n`);

    const nested = await tree.run([]);

    expect(nested.status, nested.output).toBe(1);
    expect(nested.listed?.[0]).toBe(PYTESTS);
    expect(nested.listed?.slice(1).sort()).toEqual(inList(RED_NAMES).sort());
  });

  test('begin with the folder that the suite’s component has', () => {
    const components = readFileSync(join(FRONTEND, '../../../.kubecoder/project.yaml'), 'utf8');

    const [, folder] = /^ {2}projects:frontend-unit:\n(?:(?: {4}.*)?\n)*? {4}cwd: (.+)$/m.exec(components)!;

    expect(LISTED_UNDER).toBe(`${folder}/`);
  });

  test('leave an empty file where there are none', async (context) => {
    const nested = await invented(context).run(['greens']);

    expect(nested.status, nested.output).toBe(0);
    expect(nested.listed).toEqual([]);
  });

  for (const { broken, text } of [
    { broken: 'a file that does not load', text: "import './no-such-module';" },
    { broken: 'a hook that failed', text: HOOK },
    { broken: 'an error tied to no test', text: UNCAUGHT },
  ]) {
    test(`leave no file after ${broken}`, async (context) => {
      const nested = await invented(context, { 'src/broken.test.ts': text }).run([]);

      expect(nested.status, nested.output).toBe(1);
      expect(nested.listed, nested.output).toBeNull();
    });
  }

  test('run again alone, five times each, and what the tree does not have or no suite has is named, the other suites’ without a word', async (context) => {
    const gone = inList(['src/shell/greens.test.ts > Asking > passes too', 'src/gone.test.ts > passes', 'src/shell/greens.test.ts > pass']);

    const nested = await invented(context).rerun([...inList([...RED_NAMES, PASSES]), ...OTHER_SUITES, ...OF_NO_SUITE, ...gone]);

    expect(nested.status, nested.output).toBe(1);
    expect(nested.ran.sort()).toEqual([...RED_NAMES, PASSES].sort().flatMap((name) => Array<string>(5).fill(name)));
    expect(nested.listed?.sort()).toEqual(inList(RED_NAMES).sort());
    expect(nested.output.match(/^SKIPPED .*$/gm)).toEqual([
      ...gone.map((name) => `SKIPPED ${name} - not in this tree`),
      ...OF_NO_SUITE.map((name) => `SKIPPED ${name} - under no suite's folder`),
    ]);
  });

  test('run again by the very list that a run left', async (context) => {
    const tree = invented(context);
    const { listed } = await tree.run([]);
    rmSync(tree.failedTests);

    const nested = await tree.rerun(listed!);

    expect(nested.listed?.sort(), nested.output).toEqual(listed!.sort());
    expect(nested.output).not.toContain('SKIPPED');
  });

  for (const { left, names, skipped } of [
    { left: 'the other suites’, without a word', names: OTHER_SUITES, skipped: null },
    { left: 'one the tree does not have', names: inList(['src/gone.test.ts > passes']), skipped: 'not in this tree' },
    { left: 'one of no suite’s', names: OF_NO_SUITE.slice(0, 1), skipped: "under no suite's folder" },
  ]) {
    test(`pass with nothing to execute: ${left}`, async (context) => {
      const nested = await invented(context).rerun(names);

      expect(nested.status, nested.output).toBe(0);
      expect(nested.ran).toEqual([]);
      expect(nested.listed).toEqual([]);
      expect(nested.output.match(/^SKIPPED .*$/gm)).toEqual(skipped && [`SKIPPED ${names[0]} - ${skipped}`]);
    });
  }
});
