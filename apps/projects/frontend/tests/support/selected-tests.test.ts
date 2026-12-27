/**
 * The selection a gate runs (selected-tests.ts): where DEV_CHANGED_FILES names the changed paths, a run
 * executes the tests DEV_NAMED_TESTS names, and for a change of the app's the changed specs, the specs
 * that read a changed file or import a value from a changed module and the core, and no other. Which
 * tests a change or a name takes, and what is said of them, is called with invented tests
 * (invented-suite.ts), a grep and a reporter being all that Playwright is given. What it makes of them
 * is pinned on nested runs (nested-runs.ts), the form in which it prints a name among it.
 */

import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, test, vi, type TestContext } from 'vitest';
import { begun, inventedTest, type InventedTest } from './invented-suite';
import { TEST_DIR } from './listed-tests';
import { FRONTEND, InventedTree, playwright, PLAYWRIGHT_MODULE, SELECTIONS_ARGS } from './nested-runs';
import SelectedTestsReporter, { CORE, grepOf, partsOf } from './selected-tests';

const CHANGED = `
import { expect, test } from ${PLAYWRIGHT_MODULE};

test.describe('Changing', { tag: '@outer' }, () => {
  test('fails a › b', { tag: ['@preview', '@inner'] }, () => {
    expect('this').toBe('that');
  });
});

test('passes after its first attempt', ({}, testInfo) => {
  expect(testInfo.retry).toBeGreaterThan(0);
});

test('takes a minute', { tag: '@slow' }, () => {});
`;

const READS = `
import { readFileSync } from 'node:fs';
import { test } from ${PLAYWRIGHT_MODULE};

test('reads a file', () => {
  readFileSync(new URL('../../states/states.json', import.meta.url));
});
`;

const LISTS = `
import { readdirSync } from 'node:fs';
import { test } from ${PLAYWRIGHT_MODULE};

test('lists a folder', () => {
  readdirSync('icons');
});
`;

// Names a folder, a helper, a unit test and the config, and reads none of them.
const READS_NONE = `
import { test } from ${PLAYWRIGHT_MODULE};

for (const name of ['icons', '../support/helper.ts', '../support/helper.test.ts', 'playwright.config.ts', 'other-states.json']) {
  test(\`shows \${name}\`, () => {});
}
`;

const NAMES = `
import { test } from ${PLAYWRIGHT_MODULE};

test.describe('Naming', { tag: '@outer' }, () => {
  for (const kind of ['copied', 'left']) {
    test(\`\${kind} a › b\`, { tag: ['@preview', '@inner'] }, () => {});
    test(\`\${kind} on [x] (2)\`, () => {});
    test(\`\${kind} for @ada\`, () => {});
    test(\`\${kind} by reads.spec.ts\`, () => {});
  }

  test.describe('a part', () => {
    test('one', () => {});
    test('two', () => {});
  });
});
`;

const SCREEN = `
import { test } from ${PLAYWRIGHT_MODULE};

test.describe('A screen', () => {
  test('opens', { tag: ['${CORE}', '@wire'] }, () => {});

  test('shows a detail', () => {});

  test('opens late', { tag: ['${CORE}', '@slow'] }, () => {});
});
`;

const NAMES_SPEC = 'tests/shell/names.spec.ts';
const SCREEN_SPEC = 'tests/timeline/screen.spec.ts';

const naming = (kind: string): InventedTest[] => [
  inventedTest(NAMES_SPEC, [['Naming', '@outer'], [`${kind} a › b`, '@preview', '@inner']]),
  inventedTest(NAMES_SPEC, [['Naming', '@outer'], `${kind} on [x] (2)`]),
  inventedTest(NAMES_SPEC, [['Naming', '@outer'], `${kind} for @ada`]),
  inventedTest(NAMES_SPEC, [['Naming', '@outer'], `${kind} by reads.spec.ts`]),
];
const COPIED = naming('copied');
const THE_CORE = inventedTest(SCREEN_SPEC, ['A screen', ['opens', CORE, '@wire']]);

/** The tests of NAMES and SCREEN. */
const SUITE = [
  ...COPIED,
  ...naming('left'),
  inventedTest(NAMES_SPEC, [['Naming', '@outer'], 'a part', 'one']),
  inventedTest(NAMES_SPEC, [['Naming', '@outer'], 'a part', 'two']),
  THE_CORE,
  inventedTest(SCREEN_SPEC, ['A screen', 'shows a detail']),
  inventedTest(SCREEN_SPEC, ['A screen', ['opens late', CORE, '@slow']]),
];

const namesOf = (tests: InventedTest[]): string[] => tests.map(({ name }) => name);

// Where a run prints a test: its spec with the line and the column, and what is behind it.
const placed = ({ name }: InventedTest): string => name.replace('.spec.ts', '.spec.ts:13:8');
const tagged = (test: InventedTest): string => [placed(test), ...test.reported.tags].join(' ');

/** The lines a run has a test's name in, by what each is. The nested runs below hold them against Playwright's own. */
const PRINTED = {
  'an attempt that passed': (test: InventedTest) => `  ✓   7 [invented] › ${tagged(test)} (12ms)`,
  'an attempt that failed': (test: InventedTest) => `  ✘  12 [invented] › ${tagged(test)} (1.2s)`,
  'a retry': (test: InventedTest) => `  ✘  13 [invented] › ${tagged(test)} (retry #1) (9ms)`,
  'the heading of a failure': (test: InventedTest) => `  1) [invented] › ${tagged(test)} ${'─'.repeat(9)}`,
  'the summary’s line': (test: InventedTest) => `    [invented] › ${tagged(test)} ${'─'.repeat(9)}`,
  'a run that only names them': (test: InventedTest) => `  [invented] › ${placed(test).slice(TEST_DIR.length)}`,
};

/** A printed line less what differs from one test or run to the next: its figures, a time's unit, and how wide its columns are. */
const shapeOf = (line: string): string =>
  line
    .replace(/\d+(?:\.\d+)?/g, '0')
    .replace(/\(0[a-z]+\)$/, '(0s)')
    .replace(/─+$/, '─')
    .replace(/ +/g, ' ');

/** The shapes of the lines in which a run's output names the tests of these words, each once. */
const shapesIn = (output: string, words: string): string[] =>
  [...new Set(output.split('\n').filter((line) => line.includes('[invented] › ') && line.includes(words)).map(shapeOf))].sort();

// The backend's and the unit suite's, as the runs print one and as the lists have it, one of the
// tooling's too. And another app's of tests that this one has too, and the root's.
const OTHER_SUITES = [
  'tests/api/test_items.py::TestList::test_shows[names.spec.ts › b]',
  ' FAIL  |browser| src/components/names.browser.test.tsx > Naming > shows names.spec.ts › b',
  ' FAIL  |tooling| tests/shell/names.test.ts > Naming > copied a › b',
  'apps/projects/backend/tests/api/test_items.py::TestList::test_shows[names.spec.ts › b]',
  'apps/projects/frontend/src/lib/names.test.ts > Naming',
  'src/lib/names.test.ts > Naming',
  'src/lib/names.test.ts',
  'tests/shell/names.test.ts',
  `apps/core/frontend/${NAMES_SPEC}`,
  `apps/core/frontend/${NAMES_SPEC} › Naming › copied on [x] (2)`,
  `  ✘  12 [invented] › apps/core/frontend/${NAMES_SPEC}:13:8 › Naming › copied on [x] (2) (1.2s)`,
  'scripts/tests/test_a_script.py',
  'scripts/tests/test_a_script.py::test_shows[names.spec.ts › b]',
];

// A change of the app's that takes the core alone, and changes that are none of its own: another app's,
// of a spec, a module and a file that this one has too, and the repository's.
const APPS_OWN = ['apps/projects/frontend/tests/support/helper.ts'];
const ANOTHER_APPS = [`apps/core/frontend/${NAMES_SPEC}`, 'apps/core/frontend/src/lib/rules.ts', 'apps/core/backend/states/states.json'];
const REPOSITORYS = ['.aiworkflowrc', 'apps/README.md', 'scripts/states.json'];

describe('A selection', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  /** What a run of the suite executes, given these changed paths and named tests, and what it prints last. */
  async function select(changed: string[], named: string[]): Promise<{ executed: string[]; printed: string }> {
    const parts = partsOf(changed, named, FRONTEND);
    const executed = SUITE.filter(({ grepped }) => grepOf(parts).test(grepped));
    const lines: string[] = [];
    vi.spyOn(console, 'log').mockImplementation((line: string) => void lines.push(line));
    const reporter = new SelectedTestsReporter(parts);
    reporter.onBegin(...begun(executed));
    await reporter.onExit();
    return { executed: namesOf(executed), printed: lines.map((line) => `${line}\n`).join('') };
  }

  /** The line a selection ends on, where nothing that it was given is gone. */
  const counted = (tests: number, named: number, core = 1): string =>
    `\n  🎯 ${tests} of Playwright's tests selected: changed specs 0, specs that read a changed file 0, named tests ${named}, core ${core}.\n`;

  const IMPORTS = {
    'by-alias': "import {\n  RULE,\n  type Rule,\n} from '@/lib/rules';",
    'by-path': "import { RULE } from '../../src/lib/rules';",
    'a-type': "import type { Rule } from '@/lib/rules';",
    'types-alone': "import { type Rule, type Rule as Same } from '../../src/lib/rules';",
    'another-module': "import { RULE } from '@/lib/other-rules';",
  };

  for (const { takes, changed, readers } of [
    { takes: 'a spec that reads a changed file', changed: 'apps/projects/backend/states/states.json', readers: ['tests/shell/reads.spec.ts'] },
    { takes: 'a spec that lists the folder of one', changed: 'apps/projects/frontend/public/icons/ask/open.svg', readers: ['tests/shell/lists.spec.ts'] },
    {
      takes: 'a spec that imports a value from a changed module, and none that imports a type alone',
      changed: 'apps/projects/frontend/src/lib/rules.ts',
      readers: ['tests/shell/by-alias.spec.ts', 'tests/shell/by-path.spec.ts'],
    },
    { takes: 'no spec for a module that none imports', changed: 'apps/projects/frontend/src/components/shell/names.tsx', readers: [] },
    { takes: 'the core alone for the suite’s support', changed: 'apps/projects/frontend/tests/support/helper.ts', readers: [] },
    { takes: 'the core alone for a unit test of the suite’s support', changed: 'apps/projects/frontend/tests/support/helper.test.ts', readers: [] },
    { takes: 'the core alone for the suite’s config', changed: 'apps/projects/frontend/playwright.config.ts', readers: [] },
  ]) {
    test(`takes ${takes}`, (context) => {
      const tree = new InventedTree(context, {
        'tests/shell/reads.spec.ts': READS,
        'tests/shell/lists.spec.ts': LISTS,
        'tests/shell/reads-none.spec.ts': READS_NONE,
        ...Object.fromEntries(Object.entries(IMPORTS).map(([name, line]) => [`tests/shell/${name}.spec.ts`, `${line}\n`])),
      });

      const parts = partsOf([changed], [], tree.dir);

      expect({ ...parts, readers: parts.readers.sort() }).toEqual({ changedSpecs: [], readers, named: [], core: true });
    });
  }

  test('takes a spec that reads a changed file outside every app, where another change is the app’s', (context) => {
    const tree = new InventedTree(context, { 'tests/shell/reads.spec.ts': READS });

    expect(partsOf([...APPS_OWN, 'states/states.json'], [], tree.dir).readers).toEqual(['tests/shell/reads.spec.ts']);
  });

  test('takes the suite’s own spec that imports a value from a changed module', () => {
    expect(partsOf(['apps/projects/frontend/src/lib/dashboard/figures.ts'], [], FRONTEND).readers).toContain('tests/dashboard/series.spec.ts');
  });

  test('is the core alone where nothing else is taken, less what is slow', async () => {
    expect(await select([...APPS_OWN, 'apps/projects/frontend/playwright.config.ts'], [])).toEqual({
      executed: [THE_CORE.name],
      printed: counted(1, 0),
    });
  });

  for (const { whose, changed } of [
    { whose: 'another app’s', changed: ANOTHER_APPS },
    { whose: 'the repository’s own', changed: REPOSITORYS },
    { whose: 'both', changed: [...ANOTHER_APPS, ...REPOSITORYS] },
  ]) {
    test(`is empty where no change is the app’s: ${whose}`, async (context) => {
      const tree = new InventedTree(context, { 'tests/shell/reads.spec.ts': READS, 'tests/shell/by-alias.spec.ts': IMPORTS['by-alias'] });

      expect(partsOf(changed, [], tree.dir)).toEqual({ changedSpecs: [], readers: [], named: [], core: false });
      expect(await select(changed, [])).toEqual({ executed: [], printed: counted(0, 0, 0) });
    });

    test(`has the named tests alone where no change is the app’s: ${whose}`, async () => {
      expect(await select(changed, [THE_CORE.name, COPIED[1].name, ...OTHER_SUITES])).toEqual({
        executed: [COPIED[1].name, THE_CORE.name],
        printed: counted(2, 2, 0),
      });
    });
  }

  test('goes by the folder that the components of the suite’s app have', () => {
    const components = readFileSync(join(FRONTEND, '../../../.kubecoder/project.yaml'), 'utf8');

    const folders = [...components.matchAll(/^ {2}projects:\S+:\n(?:(?: {4}.*)?\n)*? {4}cwd: (.+)$/gm)].map(([, folder]) => folder);

    expect(folders).toHaveLength(components.match(/^ {2}projects:/gm)!.length);
    expect(folders.filter((folder) => !partsOf([`${folder}/a-changed-file`], [], FRONTEND).core)).toEqual([]);
  });

  for (const [printed, asPrinted] of Object.entries(PRINTED)) {
    test(`finds a name as ${printed} has it`, async () => {
      expect(await select(APPS_OWN, COPIED.map(asPrinted))).toEqual({
        executed: [...namesOf(COPIED), THE_CORE.name],
        printed: counted(5, 4),
      });
    });
  }

  for (const { name, tests } of [
    { name: 'tests/shell/names.spec.ts', tests: 10 },
    { name: 'apps/projects/frontend/tests/shell/names.spec.ts:7', tests: 10 },
    { name: 'tests/shell/names.spec.ts › Naming', tests: 10 },
    { name: 'apps/projects/frontend/tests/shell/names.spec.ts › Naming › a part › one', tests: 1 },
    { name: 'tests/shell/names.spec.ts › Naming › copied by reads.spec.ts', tests: 1 },
    { name: '[invented] › tests/shell/names.spec.ts:13:8 › Naming › a part @outer', tests: 2 },
  ]) {
    test(`takes every test under ${name}`, async () => {
      const { executed, printed } = await select(APPS_OWN, [name]);

      expect(executed).toHaveLength(tests + 1);
      expect(printed).toBe(counted(tests + 1, tests));
    });
  }

  test('skips what the tree does not have and names it, the other suites’ names without a word', async () => {
    const gone = [
      'tests/shell/gone.spec.ts › Naming',
      'tests/shell/names.spec.ts › Naming › a pa',
      'apps/projects/frontend/tests/shell/names.spec.ts › Naming › a pa',
      'frontend/tests/shell/names.spec.ts › Naming',
      'Naming › copied on [x] (2)',
    ];

    expect(await select(['apps/projects/frontend/tests/shell/gone.spec.ts', 'apps/projects/backend/gone.json'], [...gone, ...OTHER_SUITES])).toEqual({
      executed: [THE_CORE.name],
      printed:
        '\n  NOT FOUND apps/projects/frontend/tests/shell/gone.spec.ts - a changed spec, not in this tree\n' +
        gone.map((name) => `  NOT FOUND ${name} - a named test, not in this tree\n`).join('') +
        counted(1, 0).slice(1),
    });
  });
});

describe.concurrent('A selection in a run of Playwright’s', () => {
  const invented = (context: TestContext, more: Record<string, string> = {}) =>
    new InventedTree(context, {
      'tests/shell/changed.spec.ts': CHANGED,
      'tests/shell/reads.spec.ts': READS,
      'tests/shell/lists.spec.ts': LISTS,
      'tests/shell/reads-none.spec.ts': READS_NONE,
      [NAMES_SPEC]: NAMES,
      [SCREEN_SPEC]: SCREEN,
      'states/states.json': '{}',
      'icons/ask.svg': '<svg/>',
      ...more,
    });

  const variables = (tree: InventedTree, changed: string[], named: string[]): Record<string, string> => ({
    DEV_CHANGED_FILES: tree.writeLines('changed-files.txt', changed),
    DEV_NAMED_TESTS: tree.writeLines('named-tests.txt', named),
  });

  const select = (tree: InventedTree, changed: string[], named: string[]) =>
    tree.run(SELECTIONS_ARGS, variables(tree, changed, named));

  test('is what the changes and the names give and the core, on the suite’s four workers, and lists its reds', async (context) => {
    const tree = invented(context);

    const nested = await select(
      tree,
      [
        'apps/projects/frontend/tests/shell/changed.spec.ts',
        'apps/projects/backend/states/states.json',
        'apps/projects/frontend/public/icons/ask/open.svg',
        'apps/projects/frontend/src/components/shell/names.tsx',
      ],
      [
        `apps/projects/frontend/${COPIED[0].name}`,
        PRINTED['a retry'](COPIED[1]),
        PRINTED['the summary’s line'](COPIED[2]),
        PRINTED['a run that only names them'](COPIED[3]),
      ],
    );

    expect(nested.status, nested.output).toBe(1);
    expect(nested.workers).toBe(4);
    const FAILS = inventedTest('tests/shell/changed.spec.ts', [['Changing', '@outer'], ['fails a › b', '@preview', '@inner']]);
    const FLAKY = 'tests/shell/changed.spec.ts › passes after its first attempt';
    expect(nested.executed, nested.output).toEqual({
      // The detect-flakes mode is on, and the test that is slow is out.
      [FAILS.name]: ['failed', 'failed', 'failed'],
      [FLAKY]: ['failed', 'passed'],
      'tests/shell/reads.spec.ts › reads a file': ['passed'],
      'tests/shell/lists.spec.ts › lists a folder': ['passed'],
      ...Object.fromEntries(namesOf(COPIED).map((name) => [name, ['passed']])),
      [THE_CORE.name]: ['passed'],
    });
    expect(tree.listed()?.sort()).toEqual([`apps/projects/frontend/${FAILS.name}`, `apps/projects/frontend/${FLAKY}`]);
    expect(nested.output).toMatch(
      /\n {2}🎯 9 of Playwright's tests selected: changed specs 2, specs that read a changed file 2, named tests 4, core 1\.\n$/,
    );
    expect(nested.output).not.toContain('NOT FOUND');

    // The run prints a name as the table above has it.
    expect(shapesIn(nested.output, 'fails a › b')).toEqual(
      (['an attempt that failed', 'a retry', 'the heading of a failure', 'the summary’s line'] as const)
        .map((line) => shapeOf(PRINTED[line](FAILS)))
        .sort(),
    );
    expect(shapesIn(nested.output, 'copied')).toEqual(COPIED.map((each) => shapeOf(PRINTED['an attempt that passed'](each))).sort());
  });

  test('takes a name as a run that only names its tests prints it', async (context) => {
    const { status, output } = await playwright(invented(context).dir, ['--list', 'names'], {});

    expect(status, output).toBe(0);
    expect(shapesIn(output, 'copied')).toEqual(COPIED.map((each) => shapeOf(PRINTED['a run that only names them'](each))).sort());
  });

  test('says of no name that it is gone where a spec does not load, and leaves no list', async (context) => {
    const tree = invented(context, { 'tests/shell/broken.spec.ts': "import './no-such-module';\n" });

    const nested = await select(tree, [], [COPIED[0].name]);

    expect(nested.status, nested.output).toBe(1);
    expect(nested.output).toContain('no-such-module');
    expect(nested.output).not.toContain('NOT FOUND');
    expect(nested.output).not.toContain('tests selected');
    expect(tree.listed()).toBeNull();
  });

  test('passes with nothing to execute, and says so last', async (context) => {
    const tree = invented(context);

    const nested = await select(tree, REPOSITORYS, []);

    expect(nested.status, nested.output).toBe(0);
    expect(nested.executed).toEqual({});
    expect(tree.listed()).toEqual([]);
    expect(nested.output).toMatch(
      /\n {2}🎯 0 of Playwright's tests selected: changed specs 0, specs that read a changed file 0, named tests 0, core 0\.\n$/,
    );
  });

  test('has a core of one test a spec, with one of every folder of screens and none of infrastructure', async (context) => {
    const tree = invented(context);

    // The suite's own, by a run that only names what it would execute.
    const { status, output } = await playwright(FRONTEND, ['--list'], { ...variables(tree, APPS_OWN, []), ...tree.reportInTree });

    expect(status, output).toBe(0);
    expect(output).toContain("of Playwright's tests selected: ");
    const specs = [...output.matchAll(/^ {2}\[chromium\] › (\S+?):\d+:\d+ › /gm)].map(([, spec]) => spec);
    expect([...new Set(specs)]).toEqual(specs);
    expect(specs.filter((spec) => spec.startsWith('infrastructure/'))).toEqual([]);
    const files = readdirSync(join(FRONTEND, TEST_DIR), { recursive: true, encoding: 'utf8' });
    const folders = new Set(files.filter((file) => file.endsWith('.spec.ts')).map((file) => file.split('/')[0]));
    folders.delete('infrastructure');
    expect(new Set(specs.map((spec) => spec.split('/')[0]))).toEqual(folders);
  });
});
