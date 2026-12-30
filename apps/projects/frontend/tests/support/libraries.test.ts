/**
 * The libraries as they stand (libraries.ts), on an invented one and an app that takes it, each in a folder
 * of its own, which pnpm installs: what brings a new one in, what starts Vite on none but that, and that
 * each script of this frontend's goes by it.
 */

import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { resolveConfig } from 'vite';
import { describe, expect, test, type TestContext } from 'vitest';
import { bringLibraries, librariesAsTheyStand, librariesOf } from '../../libraries';
import { FRONTEND } from './nested-runs';

const { packageManager, scripts } = JSON.parse(readFileSync(join(FRONTEND, 'package.json'), 'utf8')) as {
  packageManager: string;
  scripts: Record<string, string>;
};

const SAILS = {
  name: 'sails',
  version: '0.0.0',
  exports: { '.': './src/index.ts' },
  files: ['src', '!src/**/*.test.ts'],
};

/** An app that has the sails installed as they stand, and what changes them. */
function harbour({ onTestFinished }: TestContext) {
  const dir = mkdtempSync(join(tmpdir(), 'libraries-'));
  onTestFinished(() => rmSync(dir, { recursive: true }));
  const write = (file: string, text: string) => {
    const path = join(dir, file);
    mkdirSync(dirname(path), { recursive: true });
    // Another file by the same name, as git and an editor leave one: written into, it would be the copy's too.
    rmSync(path, { force: true });
    writeFileSync(path, text);
  };
  const app = join(dir, 'app');
  write('sails/package.json', JSON.stringify(SAILS));
  write('sails/src/index.ts', "export * from './hoist';\n");
  write('sails/src/hoist.ts', 'export const hoist = 1;\n');
  write('sails/src/hoist.test.ts', '// The first test\n');
  write('app/package.json', JSON.stringify({ name: 'app', packageManager, dependencies: { sails: 'file:../sails' } }));
  execFileSync('pnpm', ['install', '--no-frozen-lockfile'], { cwd: app, stdio: 'ignore' });

  const copy = (file: string) => join(app, 'node_modules/sails', file);
  return {
    app,
    write,
    remove: (file: string) => rmSync(join(dir, file), { recursive: true }),
    has: (file: string) => existsSync(copy(file)),
    copied: (file: string) => readFileSync(copy(file), 'utf8'),
    /** Which folder it is on the disk: every install makes a new one. */
    installed: () => statSync(copy('src')).ino,
    /** Vite's settings as it starts to serve the app, or to preview its build. */
    starts: ({ isPreview = false } = {}) =>
      resolveConfig({ root: app, configFile: false, plugins: [librariesAsTheyStand(app)] }, 'serve', 'development', 'development', isPreview),
  };
}

const HAS_CHANGED = /^sails in node_modules is not the library as it stands now\. Run in .+\/app: cexec modern-app pnpm install --frozen-lockfile/;

describe('A library that changed since the install', () => {
  test('stops Vite until it is brought in: a file replaced, one added and one removed', async (context) => {
    const { app, write, remove, has, copied, starts } = harbour(context);
    await starts();

    write('sails/src/hoist.ts', 'export const hoist = 2;\n');
    await expect(starts()).rejects.toThrow(HAS_CHANGED);
    bringLibraries(app);
    expect(copied('src/hoist.ts')).toBe('export const hoist = 2;\n');
    await starts();

    write('sails/src/knots/reef.ts', 'export const reef = 1;\n');
    await expect(starts()).rejects.toThrow(HAS_CHANGED);
    bringLibraries(app);
    expect(copied('src/knots/reef.ts')).toBe('export const reef = 1;\n');
    await starts();

    remove('sails/src/hoist.ts');
    await expect(starts()).rejects.toThrow(HAS_CHANGED);
    bringLibraries(app);
    expect(has('src/hoist.ts')).toBe(false);
    await starts();
  });

  test('is brought in where its package.json changed, and where it was never installed', async (context) => {
    const { app, write, remove, has, copied, starts } = harbour(context);

    write('sails/package.json', JSON.stringify({ ...SAILS, exports: { './hoist': './src/hoist.ts' } }));
    await expect(starts()).rejects.toThrow(HAS_CHANGED);
    bringLibraries(app);
    expect(copied('package.json')).toContain('./hoist');

    remove('app/node_modules');
    await expect(starts()).rejects.toThrow(HAS_CHANGED);
    bringLibraries(app);
    expect(has('src/hoist.ts')).toBe(true);
    await starts();
  });

  test('has other words of its own for Vite, whose cache and the browser’s go by them', async (context) => {
    const { app, write } = harbour(context);
    const { name } = librariesAsTheyStand(app);
    expect(librariesAsTheyStand(app).name).toBe(name);
    write('sails/src/hoist.ts', 'export const hoist = 2;\n');
    expect(librariesAsTheyStand(app).name).not.toBe(name);
  });

  test('stops no preview, which serves what was built', async (context) => {
    const { write, starts } = harbour(context);
    write('sails/src/hoist.ts', 'export const hoist = 2;\n');
    await starts({ isPreview: true });
  });
});

test('A library that is what it was is not installed again, nor for a test of its own, which no app gets', async (context) => {
  const { app, write, installed, starts } = harbour(context);
  const before = installed();
  bringLibraries(app);
  write('sails/src/hoist.test.ts', '// Another test\n');
  bringLibraries(app);
  expect(installed()).toBe(before);
  await starts();
});

test('Vite bundles no library ahead, and each package that one brings', async (context) => {
  const { app, write, starts } = harbour(context);
  write('sails/package.json', JSON.stringify({ ...SAILS, dependencies: { '@knots/reef': '^1.0.0', twine: '^2.0.0' }, peerDependencies: { react: '^19.0.0' } }));
  // As an install leaves it, which would ask the registry for the two.
  rmSync(join(app, 'node_modules/sails/package.json'));
  writeFileSync(join(app, 'node_modules/sails/package.json'), readFileSync(join(app, '../sails/package.json')));

  const { optimizeDeps } = await starts();

  expect(optimizeDeps.exclude).toEqual(['sails']);
  expect(optimizeDeps.include).toEqual(['sails > @knots/reef', 'sails > twine']);
});

test('Each script of this frontend’s that reads a library brings it in first', () => {
  expect(librariesOf(FRONTEND).map(({ name }) => name)).toEqual(['pilot-ui']);
  // A preview reads none, and the router's tool and the API's client are the app's alone.
  const reads = Object.keys(scripts).filter((name) => name !== 'preview' && /(?:^|&& )(?:vite|vitest|playwright|eslint|tsc|knip)\b/.test(scripts[name]));
  expect(reads).toEqual(['dev', 'build-fast', 'check:lint', 'check:type-check', 'check:knip', 'playwright', 'test:unit']);
  expect(reads.filter((name) => scripts[`pre${name}`] !== 'node libraries.ts')).toEqual([]);
});
