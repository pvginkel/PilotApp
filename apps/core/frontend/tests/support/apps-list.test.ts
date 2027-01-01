/** Which list of the apps the page has, and where its build stands, by the two settings (vite-apps-list.ts). */

import { relative, resolve } from 'node:path';
import { afterEach, expect, test, vi } from 'vitest';
import { appsList, buildFolder } from '../../vite-apps-list';

const FRONTEND = resolve(import.meta.dirname, '../..');

const OWN = 'other-apps/apps.json';

afterEach(() => vi.unstubAllEnvs());

test.each([
  ['the page of an image', undefined, undefined, OWN, 'dist'],
  ['one outside test mode that is asked for it', undefined, 'own', OWN, 'dist'],
  ['the page of Core’s own suite', 'true', undefined, 'tests/tiny-app/apps.json', 'dist'],
  ['that of an app’s suite', 'true', 'own', OWN, 'node_modules/.tmp/own-apps'],
])('%s', (_, testMode, apps, list, folder) => {
  vi.stubEnv('VITE_TEST_MODE', testMode);
  vi.stubEnv('TEST_MODE_APPS', apps);
  expect([appsList(), buildFolder()].map((path) => relative(FRONTEND, path))).toEqual([list, folder]);
});
