/** The page as it is served, before any script runs: what of index.html no other file repeats, and that the unit suite's page has the rest as it stands there. */

import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test } from 'vitest';

const read = (path: string) => readFileSync(join(import.meta.dirname, path), 'utf8');
const PAGE = read('../index.html');

test('the page is titled “Pilot - AI powered work orchestration”', () => {
  expect(/<title>(.*)<\/title>/.exec(PAGE)?.[1]).toBe('Pilot - AI powered work orchestration');
});

test('a phone’s keyboard shrinks the page, the viewport resizing its content, where Chrome would pan it', () => {
  const viewport = /<meta name="viewport" content="([^"]*)"/.exec(PAGE)?.[1];
  expect(viewport?.split(',').map((part) => part.trim())).toContain('interactive-widget=resizes-content');
});

test('the unit suite’s page has the same theme-colors and viewport', () => {
  const metas = (html: string) => html.match(/<meta name="(theme-color|viewport)"[^>]*>/g);
  expect(metas(PAGE)).toHaveLength(4);
  expect(metas(read('testing/tester.html'))).toEqual(metas(PAGE));
});
