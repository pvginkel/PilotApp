/**
 * What brings pilot-ui in (libraries.ts), read from the copy that it replaces: that it does so from a copy that
 * hasn't got it yet and from none, on an invented pilot-ui and a library that takes it, which pnpm installs, and
 * that each script that reads pilot-ui goes by it. What it does from a copy that has it is pilot-ui's
 * libraries.test.ts's.
 */

import { execFileSync } from 'node:child_process';
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { librariesOf } from 'pilot-ui/libraries';
import { expect, test, type TestContext } from 'vitest';

const LIBRARY = join(import.meta.dirname, '..');

const { packageManager, scripts } = JSON.parse(readFileSync(join(LIBRARY, 'package.json'), 'utf8')) as {
  packageManager: string;
  scripts: Record<string, string>;
};

const TOOL = readFileSync(join(LIBRARY, 'node_modules/pilot-ui/src/libraries.js'), 'utf8');

/** What pilot-ui's package.json gives out: with the tool, or as it was before. */
const manifest = (exports: Record<string, string>) => JSON.stringify({ name: 'pilot-ui', version: '0.0.0', type: 'module', exports, files: ['src'] });
const WITH_IT = manifest({ './libraries': './src/libraries.js' });
const BEFORE_IT = manifest({ '.': './src/index.ts' });

/** A library with this one's libraries.ts, beside the pilot-ui that it takes; nothing is installed yet. */
function harbour({ onTestFinished }: TestContext) {
  const dir = mkdtempSync(join(tmpdir(), 'first-copy-'));
  onTestFinished(() => rmSync(dir, { recursive: true }));
  const quay = join(dir, 'quay');
  const write = (file: string, text: string) => {
    const path = join(dir, file);
    mkdirSync(dirname(path), { recursive: true });
    // Another file by the same name, as git and an editor leave one: written into, it would be the copy's too.
    rmSync(path, { force: true });
    writeFileSync(path, text);
  };
  write('pilot-ui/package.json', WITH_IT);
  write('pilot-ui/src/libraries.js', TOOL);
  write('quay/package.json', JSON.stringify({ name: 'quay', type: 'module', packageManager, devDependencies: { 'pilot-ui': 'file:../pilot-ui' } }));
  copyFileSync(join(LIBRARY, 'libraries.ts'), join(quay, 'libraries.ts'));
  const pnpm = (...args: string[]) => execFileSync('pnpm', args, { cwd: quay, stdio: 'ignore' });
  pnpm('install', '--lockfile-only');

  const copy = (file: string) => join(quay, 'node_modules/pilot-ui', file);
  return {
    write,
    remove: (file: string) => rmSync(join(dir, file)),
    install: () => pnpm('install', '--frozen-lockfile'),
    /** Runs libraries.ts, as a script's `pre` does. */
    bring: () => execFileSync(process.execPath, ['libraries.ts'], { cwd: quay, stdio: 'ignore' }),
    has: (file: string) => existsSync(copy(file)),
    copied: (file: string) => readFileSync(copy(file), 'utf8'),
    /** Which folder it is on the disk: every install makes a new one. */
    installed: () => statSync(copy('src')).ino,
  };
}

test('A checkout that has nothing installed gets pilot-ui in, and nothing is installed again after that', (context) => {
  const { bring, copied, installed } = harbour(context);

  bring();

  expect(copied('src/libraries.js')).toBe(TOOL);
  const first = installed();
  bring();
  expect(installed()).toBe(first);
});

test('A copy of pilot-ui from before it brought itself in is replaced by one that does', (context) => {
  const { write, remove, install, bring, has, copied } = harbour(context);
  write('pilot-ui/package.json', BEFORE_IT);
  write('pilot-ui/src/index.ts', 'export const sails = 1;\n');
  remove('pilot-ui/src/libraries.js');
  install();
  write('pilot-ui/package.json', WITH_IT);
  write('pilot-ui/src/libraries.js', TOOL);
  expect(has('src/libraries.js')).toBe(false);

  bring();

  expect(copied('package.json')).toBe(WITH_IT);
  expect(copied('src/libraries.js')).toBe(TOOL);
});

test('A copy whose own way to bring it in is broken, or goes by another name, is replaced as pilot-ui is mended', (context) => {
  const { write, install, bring, copied } = harbour(context);
  for (const broken of ['export function bringLibraries( {\n', 'export function fetchLibraries() {}\n']) {
    write('pilot-ui/src/libraries.js', broken);
    install();
    expect(copied('src/libraries.js')).toBe(broken);
    write('pilot-ui/src/libraries.js', TOOL);

    bring();

    expect(copied('src/libraries.js')).toBe(TOOL);
  }
});

test('A copy that has it brings in what changed since', (context) => {
  const { write, install, bring, copied } = harbour(context);
  install();
  write('pilot-ui/src/index.ts', 'export const sails = 2;\n');

  bring();

  expect(copied('src/index.ts')).toBe('export const sails = 2;\n');
});

test('Each script that reads pilot-ui brings it in first', () => {
  expect(librariesOf(LIBRARY).map(({ name }) => name)).toEqual(['pilot-ui']);
  const reads = Object.keys(scripts).filter((name) => /^(?:vitest|eslint|tsc|knip)\b/.test(scripts[name]));
  expect(reads).toEqual(['check:lint', 'check:type-check', 'check:knip', 'test:unit']);
  expect(reads.filter((name) => scripts[`pre${name}`] !== 'node libraries.ts')).toEqual([]);
});
