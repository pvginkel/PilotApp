/** The icons at the page's root, each a copy of its render in assets/icon/, whose README.txt says how one is made. */

import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, test } from 'vitest';

const FRONTEND = resolve(import.meta.dirname, '../..');

test.each([
  ['favicon.png', 'tower-blue-384.png'],
  ['icon-192.png', 'tower-blue-192.png'],
  ['icon-512.png', 'tower-blue-512.png'],
  ['icon-512-maskable.png', 'tower-blue-512-maskable.png'],
  ['logo.png', 'tower-white-96.png'],
  ['badge.png', 'tower-badge-96.png'],
])('%s is the render %s', (icon, render) => {
  expect(readFileSync(resolve(FRONTEND, 'public', icon)).equals(readFileSync(resolve(FRONTEND, 'assets/icon', render)))).toBe(true);
});
