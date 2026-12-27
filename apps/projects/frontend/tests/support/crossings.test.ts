/**
 * The lint rules that keep the dashboard's code and the main app's from importing each other
 * (eslint.app.crossings.js): which imports are refused, whose a file is, and what the list of today's
 * may hold. Called by ESLint's own Linter with an invented list over an invented `src/`, and once on
 * the frontend's whole config, so that what is pinned is the rules as they are turned on.
 */

import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { Linter } from 'eslint';
import tseslint from 'typescript-eslint';
import { afterAll, describe, expect, test } from 'vitest';
import { crossings, crossingsList } from '../../eslint.app.crossings.js';
import config from '../../eslint.config.js';
import { FRONTEND } from './nested-runs';

const LIST = {
  DASHBOARD: ['components/dashboard/', 'hooks/use-focus', 'hooks/use-focus-ring'],
  SHARED: ['components/shared/', 'lib/keys'],
  FROM_DASHBOARD: ['components/dashboard/rows -> lib/screens'],
  INTO_DASHBOARD: ['routes/home -> components/dashboard/index'],
};

const tree = mkdtempSync(join(tmpdir(), 'crossings-'));
const SRC = join(tree, 'src');

for (const file of [
  'components/chat/quote.tsx',
  'components/dashboard/dashboard.css',
  'components/dashboard/index.ts',
  'components/dashboard/rows.tsx',
  'components/shared/avatar.tsx',
  'hooks/use-focus.ts',
  'hooks/use-focus-ring.browser.test.tsx',
  'lib/keys.ts',
  'lib/screens.ts',
  'routes/home.tsx',
]) {
  mkdirSync(dirname(join(SRC, file)), { recursive: true });
  writeFileSync(join(SRC, file), '');
}

afterAll(() => rmSync(tree, { recursive: true }));

const invented = new Linter({ cwd: tree });

const configOf = (rule: unknown) =>
  [
    {
      files: ['**/*.{js,ts,tsx}'],
      languageOptions: { parser: tseslint.parser },
      plugins: { app: { rules: { rule } } },
      rules: { 'app/rule': 'error' },
    },
  ] as Linter.Config[];

const refusals = (said: Linter.LintMessage[]) => said.map(({ messageId, message }) => messageId ?? message);

/** What lint says of a file of the invented `src/`, `source` its text. */
const said = (file: string, source: string) => invented.verify(source, configOf(crossings(LIST, SRC)), join(SRC, file));

const importing = (file: string, address: string) => refusals(said(file, `import { it } from '${address}';`));

describe('A crossing', () => {
  for (const [what, file, address, refused] of [
    ['of the main app into the dashboard', 'components/chat/quote.tsx', '@/components/dashboard/rows', 'crossing'],
    ['of the dashboard into the main app', 'hooks/use-focus.ts', '@/lib/screens', 'crossing'],
    ['of a shared file into the dashboard', 'lib/keys.ts', '@/hooks/use-focus', 'shared'],
    ['of a file that is not on the disk', 'components/chat/new.tsx', '@/components/dashboard/new', 'crossing'],
  ]) {
    test(`is refused: one ${what}`, () => {
      expect(importing(file, address)).toEqual([refused]);
    });
  }

  for (const [what, file, address] of [
    ['of the dashboard’s own', 'hooks/use-focus.ts', '@/components/dashboard/rows'],
    ['of the main app’s own', 'components/chat/quote.tsx', '@/lib/screens'],
    ['of the dashboard into what is shared', 'hooks/use-focus.ts', '@/lib/keys'],
    ['of the main app into what is shared', 'components/chat/quote.tsx', '@/components/shared/avatar'],
    ['of a shared file into the main app', 'components/shared/avatar.tsx', '@/lib/screens'],
    ['of a package', 'components/chat/quote.tsx', '@tanstack/react-query'],
    ['of a file outside src/', 'hooks/use-focus.ts', '../../git-rev'],
  ]) {
    test(`is no import ${what}`, () => {
      expect(importing(file, address)).toEqual([]);
    });
  }

  for (const [kind, source] of Object.entries({
    'an import': "import { Rows } from '@/components/dashboard/rows';",
    'a default import': "import Rows from '@/components/dashboard/rows';",
    'an import of a type': "import type { Row } from '@/components/dashboard/rows';",
    'an import for its effect': "import '@/components/dashboard/dashboard.css';",
    'an export': "export { Rows } from '@/components/dashboard/rows';",
    'an export of all': "export * from '@/components/dashboard/rows';",
    'an import as the app runs': "const rows = () => import('@/components/dashboard/rows');",
    'one with its address in backticks': 'const rows = () => import(`@/components/dashboard/rows`);',
    'an import in a type': "type Row = import('@/components/dashboard/rows').Row;",
    'one of all its types': "type Rows = typeof import('@/components/dashboard/rows');",
  })) {
    test(`is seen in ${kind}`, () => {
      expect(refusals(said('components/chat/quote.tsx', source))).toEqual(['crossing']);
    });
  }

  for (const [how, address, imported] of [
    ['the alias', '@/components/dashboard/rows', 'components/dashboard/rows'],
    ['a relative path', '../dashboard/rows', 'components/dashboard/rows'],
    ['its name with its extension', '../dashboard/rows.tsx', 'components/dashboard/rows'],
    ['its folder, for its index', '@/components/dashboard', 'components/dashboard/index'],
    ['its folder by a relative path', '../dashboard', 'components/dashboard/index'],
    ['its path, a stylesheet', '../dashboard/dashboard.css', 'components/dashboard/dashboard.css'],
    ['its path with a query', '../dashboard/dashboard.css?inline', 'components/dashboard/dashboard.css'],
  ]) {
    test(`names the file imported by ${how}`, () => {
      const [{ message }] = said('components/chat/quote.tsx', `import '${address}';`);

      expect(message).toContain(`components/chat/quote is the main app's and ${imported} is the dashboard's,`);
    });
  }

  for (const [whose, file, refused] of [
    ['the dashboard’s beside a module of its own', 'hooks/use-focus.test.ts', []],
    ['the dashboard’s in the browser', 'hooks/use-focus.browser.test.tsx', []],
    ['the dashboard’s on a touch screen', 'hooks/use-focus.touch.test.tsx', []],
    ['the dashboard’s where it is named itself', 'hooks/use-focus-ring.browser.test.tsx', []],
    ['the main app’s beside a module of its own', 'lib/screens.test.ts', ['crossing']],
    ['the main app’s where nothing names it', 'hooks/use-focus-lost.browser.test.tsx', ['crossing']],
    ['shared beside a shared module', 'lib/keys.browser.test.tsx', ['shared']],
  ] as const) {
    test(`is judged of a unit test as ${whose}`, () => {
      expect(importing(file, '@/components/dashboard/rows')).toEqual(refused);
    });
  }

  test('is let be where it is listed, and there alone', () => {
    expect(importing('components/dashboard/rows.tsx', '@/lib/screens')).toEqual([]);
    expect(importing('routes/home.tsx', '../components/dashboard')).toEqual([]);
    expect(importing('components/dashboard/rows.test.tsx', '@/lib/screens')).toEqual(['crossing']);
  });

  test('is refused in the list once its file no longer has it', () => {
    const [{ messageId, message, line }, ...more] = said('components/dashboard/rows.tsx', "\nimport { useKeys } from '@/lib/keys';");

    expect([messageId, line, more]).toEqual(['gone', 1, []]);
    expect(message).toBe('This file no longer imports lib/screens. Take its line out of the exceptions in eslint.app.crossings-list.js.');
  });

  test('is said with whose each file is, where that is written, and that no new one is listed', () => {
    const [{ message }] = said('hooks/use-focus.ts', "import '@/lib/screens';");

    expect(message).toBe(
      "hooks/use-focus is the dashboard's and lib/screens is the main app's, and the two do not import each other. " +
        "If a file's side is wrong, or the file is new, say in eslint.app.crossings-list.js whose it is. " +
        'The exceptions there only get fewer: a new crossing is not added to them.',
    );
  });
});

describe('The list', () => {
  /** The list's text, a line to each of its own, with `more` at the ends of its parts. */
  const textOf = (more: Partial<typeof LIST>) =>
    Object.entries(LIST)
      .map(([part, lines]) => `export const ${part} = ${JSON.stringify([...lines, ...(more[part as keyof typeof LIST] ?? [])], null, 2)}`)
      .join('\n');

  /** Each fault lint finds in it, with the line it is said at. */
  const faults = (more: Partial<typeof LIST>) => {
    const text = textOf(more);
    return invented
      .verify(text, configOf(crossingsList(SRC)), join(tree, 'list.js'))
      .map(({ messageId, message, line }) => [messageId ?? message, text.split('\n')[line - 1].replace(/^ *"|",?$/g, '')]);
  };

  test('is let be where every line of it holds', () => {
    expect(faults({})).toEqual([]);
  });

  for (const [what, part, line, fault] of [
    ['a file that is not there', 'DASHBOARD', 'hooks/use-gone', 'noFile'],
    ['a folder that is not there', 'SHARED', 'lib/gone/', 'noFile'],
    ['a file with its extension', 'SHARED', 'lib/screens.ts', 'noFile'],
    ['a file that both sides name', 'SHARED', 'hooks/use-focus', 'claimedTwice'],
    ['a folder that holds a file named already', 'SHARED', 'hooks/', 'claimedTwice'],
    ['an exception whose importer is not there', 'FROM_DASHBOARD', 'hooks/use-gone -> lib/screens', 'noFile'],
    ['an exception whose imported file is not there', 'INTO_DASHBOARD', 'lib/screens -> components/dashboard/gone', 'noFile'],
    ['an exception on one side', 'FROM_DASHBOARD', 'hooks/use-focus -> components/dashboard/rows', 'noCrossing'],
    ['an exception of a shared file', 'FROM_DASHBOARD', 'hooks/use-focus -> lib/keys', 'noCrossing'],
    ['an exception of the other direction', 'FROM_DASHBOARD', 'lib/screens -> hooks/use-focus', 'noCrossing'],
    ['an exception listed twice', 'INTO_DASHBOARD', 'routes/home -> components/dashboard/index', 'listedTwice'],
  ]) {
    test(`is refused ${what}, at its line`, () => {
      expect(faults({ [part]: [line] })).toEqual([[fault, line]]);
    });
  }

  test('takes an exception of a shared file that imports the dashboard’s', () => {
    expect(faults({ INTO_DASHBOARD: ['lib/keys -> hooks/use-focus'] })).toEqual([]);
  });
});

test('The frontend’s config turns both rules on, over src/ and over the list alone', () => {
  const linter = new Linter({ cwd: FRONTEND });
  const rulesOn = (source: string, file: string) =>
    linter
      .verify(source, config as Linter.Config[], join(FRONTEND, file))
      .map(({ ruleId }) => ruleId)
      // A source that does not parse is no rule's to refuse, and would pass for one that is let be.
      .filter((ruleId) => ruleId === null || ruleId.startsWith('app/crossings'));
  const crossing = "import '@/components/dashboard/invented';";
  const list = "export const DASHBOARD = ['invented/'], SHARED = [], FROM_DASHBOARD = [], INTO_DASHBOARD = [];";

  expect(rulesOn(crossing, 'src/components/shell/invented.tsx')).toEqual(['app/crossings']);
  expect(rulesOn(crossing, 'src/testing/invented.ts')).toEqual(['app/crossings']);
  expect(rulesOn(crossing, 'src/components/shell/invented.browser.test.tsx')).toEqual(['app/crossings']);
  expect(rulesOn(crossing, 'tests/shell/invented.spec.ts')).toEqual([]);
  expect(rulesOn(crossing, 'tests/support/invented.test.ts')).toEqual([]);
  expect(rulesOn(list, 'eslint.app.crossings-list.js')).toEqual(['app/crossings-list']);
  expect(rulesOn(list, 'eslint.app.config.js')).toEqual([]);
});
