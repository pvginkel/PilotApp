/** The page as it is served, before any script runs: what of index.html no other file repeats. */

import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test } from 'vitest';

const PAGE = readFileSync(join(import.meta.dirname, '../index.html'), 'utf8');

test('the page is titled “Pilot - AI powered work orchestration”', () => {
  expect(/<title>(.*)<\/title>/.exec(PAGE)?.[1]).toBe('Pilot - AI powered work orchestration');
});

test('a phone’s keyboard shrinks the app, the viewport resizing its content, where Chrome would pan the page', () => {
  const viewport = /<meta name="viewport" content="([^"]*)"/.exec(PAGE)?.[1];
  expect(viewport?.split(',').map((part) => part.trim())).toContain('interactive-widget=resizes-content');
});
