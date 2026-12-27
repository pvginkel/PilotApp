/**
 * The page server's settings, read from the nginx.conf that the Dockerfile copies: which location
 * nginx picks for a path, by nginx's own rule — an exact `=` match; else the longest prefix, kept if
 * it is `^~`; else the first regex in file order that matches; else that longest prefix. A regex
 * location in front of /api/ would answer its paths from the static root. No browser and no worker's
 * services: the plain test of @playwright/test.
 */

import { readdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, test } from '@playwright/test';
import { DEFAULT_BACKEND_PORT, DEFAULT_FRONTEND_PORT } from '@/lib/consts';

interface Location {
  modifier: string;
  path: string;
  /** Its directives, each a line without its semicolon. */
  directives: string[];
}

const FRONTEND = resolve(import.meta.dirname, '..');

const settings = readFileSync(resolve(FRONTEND, 'nginx.conf'), 'utf8').replace(/^\s*#.*$/gm, '');

const locations: Location[] = [...settings.matchAll(/^\s*location\s+(?:(=|\^~|~\*?)\s+)?(\S+)\s*\{([^}]*)\}/gm)].map(
  ([, modifier = '', path, body]) => ({
    modifier,
    path,
    directives: body.split(';').map(line => line.trim()).filter(Boolean),
  })
);

/** The directives of the location nginx answers the path from. */
function served(path: string): string[] {
  const exact = locations.find(each => each.modifier === '=' && each.path === path);
  if (exact) return exact.directives;

  const [longest] = locations
    .filter(each => ['', '^~'].includes(each.modifier) && path.startsWith(each.path))
    .sort((a, b) => b.path.length - a.path.length);
  if (longest.modifier === '^~') return longest.directives;

  const regex = locations.find(
    each => each.modifier.startsWith('~') && new RegExp(each.path, each.modifier === '~*' ? 'i' : '').test(path)
  );
  return (regex ?? longest).directives;
}

test.describe('The page server', () => {
  test('passes every path under /api/ on to the backend in its pod, whatever its extension', { tag: '@platform' }, () => {
    for (const path of ['/api/ui-setup', '/api/docs/openapi.json', '/api/sample.png', '/api/sample.JS']) {
      expect(served(path), path).toEqual([
        `proxy_pass http://127.0.0.1:${DEFAULT_BACKEND_PORT}`,
        'include /etc/nginx/snippets/proxy.conf',
      ]);
    }
  });

  test('passes nothing else on', { tag: '@platform' }, () => {
    const passing = locations.filter(({ directives }) => directives.some(each => each.startsWith('proxy_pass')));
    expect(passing.map(({ path }) => path)).toEqual(['/api/']);
  });

  test('answers every other path with the page, which the browser never keeps', { tag: '@platform' }, () => {
    expect(settings).toMatch(new RegExp(String.raw`^\s*listen ${DEFAULT_FRONTEND_PORT};$`, 'm'));
    expect(served('/')).toEqual(['try_files $uri $uri/ /index.html']);
    expect(served('/any/path')).toEqual(['try_files $uri $uri/ /index.html']);
    expect(served('/index.html')).toContain('add_header Cache-Control "no-cache, no-store, must-revalidate"');
  });

  test('has the browser keep the build’s hashed assets for a year and ask again for every file of the root', { tag: '@platform' }, () => {
    expect(served('/assets/index-3f9a1c.js')).toEqual(['expires 1y', 'add_header Cache-Control "public, immutable"']);

    const files = [...readdirSync(resolve(FRONTEND, 'public')), 'version.json'];
    expect(files).toContain('favicon.png');
    for (const file of files) {
      expect(served(`/${file}`), file).toEqual(['add_header Cache-Control "no-cache"']);
    }
  });
});
