/**
 * The selection a gate runs (tests/support/selected-tests.ts): where DEV_CHANGED_FILES names the
 * changed paths, a run executes the changed specs, the specs that read a changed file or import a
 * value from a changed module, the tests DEV_NAMED_TESTS names and the core, and no other. Pinned on
 * nested runs of invented tests
 * (tests/support/nested-runs.ts), and on the suite's own specs by runs that only name what they
 * would execute.
 */

import { existsSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { TEST_DIR } from '../support/listed-tests';
import { FRONTEND, InventedTree, playwright, PLAYWRIGHT_MODULE, SELECTIONS_ARGS } from '../support/nested-runs';
import { CORE } from '../support/selected-tests';

const CHANGED = `
import { expect, test } from ${PLAYWRIGHT_MODULE};

test('fails', () => {
  expect('this').toBe('that');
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

// Names a folder, a helper and the config, and reads none of them.
const READS_NONE = `
import { test } from ${PLAYWRIGHT_MODULE};

for (const name of ['icons', '../support/helper.ts', 'playwright.config.ts', 'other-states.json']) {
  test(\`shows \${name}\`, () => {});
}
`;

// Red where INVENTED_BREAK is set.
const NAMES = `
import { expect, test } from ${PLAYWRIGHT_MODULE};

const holds = () => expect(process.env.INVENTED_BREAK).toBeUndefined();

test.describe('Naming', { tag: '@outer' }, () => {
  for (const kind of ['copied', 'left']) {
    test(\`\${kind} a › b\`, { tag: ['@preview', '@inner'] }, holds);
    test(\`\${kind} on [x] (2)\`, holds);
    test(\`\${kind} for @ada\`, holds);
    test(\`\${kind} by reads.spec.ts\`, holds);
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
  test('opens', { tag: '${CORE}' }, () => {});

  test('shows a detail', () => {});

  test('opens late', { tag: ['${CORE}', '@slow'] }, () => {});
});
`;

const COPIED = ['a › b', 'on [x] (2)', 'for @ada', 'by reads.spec.ts'].map(
  title => `tests/shell/names.spec.ts › Naming › copied ${title}`
);
const THE_CORE = 'tests/timeline/screen.spec.ts › A screen › opens';

// The unit suite's as its own runs print one, and as its lists have it.
const OTHER_SUITES = [
  'tests/api/test_items.py::TestList::test_shows[names.spec.ts › b]',
  ' FAIL  |browser| src/components/names.browser.test.tsx > Naming > shows names.spec.ts › b',
  'src/lib/names.test.ts > Naming',
  'src/lib/names.test.ts',
];

test.describe('A selection', () => {
  let tree: InventedTree;

  test.beforeEach(() => {
    test.setTimeout(90_000);
    tree = new InventedTree({
      'tests/shell/changed.spec.ts': CHANGED,
      'tests/shell/reads.spec.ts': READS,
      'tests/shell/lists.spec.ts': LISTS,
      'tests/shell/reads-none.spec.ts': READS_NONE,
      'tests/shell/names.spec.ts': NAMES,
      'tests/timeline/screen.spec.ts': SCREEN,
      'states/states.json': '{}',
      'icons/ask.svg': '<svg/>',
    });
  });

  test.afterEach(() => {
    tree.remove();
  });

  function variables(changed: string[], named: string[]): Record<string, string> {
    return {
      DEV_CHANGED_FILES: tree.writeLines('changed-files.txt', changed),
      DEV_NAMED_TESTS: tree.writeLines('named-tests.txt', named),
      DEV_FAILED_TESTS: tree.failedTests,
    };
  }

  function select(changed: string[], named: string[]) {
    return tree.run(SELECTIONS_ARGS, variables(changed, named));
  }

  test('is what the changes and the names give and the core, on the suite’s four workers, and lists its reds', () => {
    const nested = select(
      [
        'frontend/tests/shell/changed.spec.ts',
        'backend/states/states.json',
        'frontend/public/icons/ask/open.svg',
        'frontend/src/components/shell/names.tsx',
      ],
      [COPIED[0]]
    );

    expect(nested.status, nested.output).toBe(1);
    expect(nested.workers).toBe(4);
    expect(nested.executed).toEqual({
      // The detect-flakes mode is on, and the test that is slow is out.
      'tests/shell/changed.spec.ts › fails': ['failed', 'failed', 'failed'],
      'tests/shell/changed.spec.ts › passes after its first attempt': ['failed', 'passed'],
      'tests/shell/reads.spec.ts › reads a file': ['passed'],
      'tests/shell/lists.spec.ts › lists a folder': ['passed'],
      [COPIED[0]]: ['passed'],
      [THE_CORE]: ['passed'],
    });
    expect(tree.listed().sort()).toEqual([
      'tests/shell/changed.spec.ts › fails',
      'tests/shell/changed.spec.ts › passes after its first attempt',
    ]);
    expect(nested.output).toMatch(
      /\n {2}🎯 6 of Playwright's tests selected: changed specs 2, specs that read a changed file 2, named tests 1, core 1\.\n$/
    );
    expect(nested.output).not.toContain('NOT FOUND');
  });

  test('takes the core alone for the suite’s support and its config', () => {
    const nested = select(['frontend/tests/support/helper.ts', 'frontend/playwright.config.ts'], []);

    expect(nested.status, nested.output).toBe(0);
    expect(Object.keys(nested.executed)).toEqual([THE_CORE]);
    expect(tree.listed()).toEqual([]);
  });

  test('takes a spec that imports a value from a changed module, and none that imports a type alone', () => {
    tree.write('tsconfig.json', '{ "compilerOptions": { "baseUrl": ".", "paths": { "@/*": ["./src/*"] } } }');
    tree.write('src/lib/rules.ts', 'export interface Rule {}\n\nexport const RULE: Rule = {};\n');
    tree.write('src/lib/other-rules.ts', 'export const RULE = {};\n');
    const IMPORTS = {
      'by-alias': "import {\n  RULE,\n  type Rule,\n} from '@/lib/rules';",
      'by-path': "import { RULE } from '../../src/lib/rules';",
      'a-type': "import type { Rule } from '@/lib/rules';",
      'types-alone': "import { type Rule, type Rule as Same } from '../../src/lib/rules';",
      'another-module': "import { RULE } from '@/lib/other-rules';",
    };
    for (const [name, line] of Object.entries(IMPORTS)) {
      tree.write(
        `tests/shell/${name}.spec.ts`,
        `${line}\nimport { test } from ${PLAYWRIGHT_MODULE};\n\ntest('holds', () => {});\n`
      );
    }

    const nested = select(['frontend/src/lib/rules.ts'], []);

    expect(nested.status, nested.output).toBe(0);
    expect(Object.keys(nested.executed).sort()).toEqual([
      'tests/shell/by-alias.spec.ts › holds',
      'tests/shell/by-path.spec.ts › holds',
      THE_CORE,
    ]);
    expect(nested.output).toContain('specs that read a changed file 2, named tests 0, core 1.');
  });

  for (const { printed, args, env, times } of [
    { printed: 'a run', args: ['names'], env: {}, times: 1 },
    { printed: 'a run that only names them', args: ['names', '--list'], env: {}, times: 1 },
    // Each of three attempts, the failure's heading and the summary's line.
    { printed: 'a red run', args: ['names', '-g', 'copied'], env: { INVENTED_BREAK: 'in' }, times: 5 },
  ]) {
    test(`finds a name as ${printed} prints it`, () => {
      const { output } = playwright(tree.dir, args, env);
      const lines = output.split('\n').filter(line => line.includes('› Naming › copied'));
      expect(lines, output).toHaveLength(COPIED.length * times);

      const nested = select([], lines);

      expect(nested.status, nested.output).toBe(0);
      expect(Object.keys(nested.executed).sort()).toEqual([...COPIED, THE_CORE].sort());
      expect(nested.output).toContain('named tests 4, core 1.');
      expect(nested.output).not.toContain('NOT FOUND');
    });
  }

  for (const { name, tests } of [
    { name: 'tests/shell/names.spec.ts', tests: 10 },
    { name: 'frontend/tests/shell/names.spec.ts:7', tests: 10 },
    { name: 'tests/shell/names.spec.ts › Naming', tests: 10 },
    { name: '[invented] › tests/shell/names.spec.ts:13:8 › Naming › a part @outer', tests: 2 },
  ]) {
    test(`takes every test under ${name}`, () => {
      const nested = select([], [name]);

      expect(nested.status, nested.output).toBe(0);
      expect(Object.keys(nested.executed)).toHaveLength(tests + 1);
      expect(nested.output).toContain(`named tests ${tests}, core 1.`);
      expect(nested.output).not.toContain('NOT FOUND');
    });
  }

  test('skips what the tree does not have and names it, the other suites’ names without a word', () => {
    const gone = [
      'tests/shell/gone.spec.ts › Naming',
      'tests/shell/names.spec.ts › Naming › a pa',
      'Naming › copied on [x] (2)',
    ];

    const nested = select(['frontend/tests/shell/gone.spec.ts', 'backend/gone.json'], [...gone, ...OTHER_SUITES]);

    expect(nested.status, nested.output).toBe(0);
    expect(Object.keys(nested.executed)).toEqual([THE_CORE]);
    expect(nested.output).toContain(
      '  NOT FOUND frontend/tests/shell/gone.spec.ts - a changed spec, not in this tree\n' +
        gone.map(name => `  NOT FOUND ${name} - a named test, not in this tree\n`).join('')
    );
    for (const name of OTHER_SUITES) expect(nested.output).not.toContain(name);
  });

  test('says of no name that it is gone where a spec does not load, and leaves no list', () => {
    tree.write('tests/shell/broken.spec.ts', "import './no-such-module';\n");

    const nested = select([], [COPIED[0]]);

    expect(nested.status, nested.output).toBe(1);
    expect(nested.output).toContain('no-such-module');
    expect(nested.output).not.toContain('NOT FOUND');
    expect(existsSync(tree.failedTests)).toBe(false);
  });

  test('passes with nothing to execute', () => {
    tree.write('tests/timeline/screen.spec.ts', SCREEN.replaceAll(CORE, '@preview'));

    const nested = select([], []);

    expect(nested.status, nested.output).toBe(0);
    expect(nested.executed).toEqual({});
    expect(tree.listed()).toEqual([]);
  });

  /** The spec of each test of the suite itself that a gate over these changes would run. */
  function specsOfTheSuite(changed: string[]): string[] {
    const { status, output } = playwright(FRONTEND, ['--list'], variables(changed, []));
    expect(status, output).toBe(0);
    expect(output).toContain("of Playwright's tests selected: ");
    return [...output.matchAll(/^ {2}\[chromium\] › (\S+?):\d+:\d+ › /gm)].map(([, spec]) => spec);
  }

  for (const { path, spec } of [
    { path: 'frontend/nginx.conf', spec: 'infrastructure/nginx.spec.ts' },
    { path: 'frontend/public/new-icon.svg', spec: 'infrastructure/nginx.spec.ts' },
    { path: 'frontend/src/lib/config/new-version.ts', spec: 'infrastructure/deployment/deployment-banner.spec.ts' },
  ]) {
    test(`takes the suite’s spec that rests on ${path}`, () => {
      // By the path alone, since no spec of infrastructure has a test in the core (below).
      expect(specsOfTheSuite([path])).toContain(spec);
    });
  }

  test('has a core of one test a spec, with one of every folder of screens and none of infrastructure', () => {
    const specs = specsOfTheSuite([]);

    expect([...new Set(specs)]).toEqual(specs);
    expect(specs.filter(spec => spec.startsWith('infrastructure/'))).toEqual([]);
    const files = readdirSync(join(FRONTEND, TEST_DIR), { recursive: true, encoding: 'utf8' });
    const folders = new Set(files.filter(file => file.endsWith('.spec.ts')).map(file => file.split('/')[0]));
    folders.delete('infrastructure');
    expect(new Set(specs.map(spec => spec.split('/')[0]))).toEqual(folders);
  });
});
