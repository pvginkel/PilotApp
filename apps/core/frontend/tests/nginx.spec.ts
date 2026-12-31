/**
 * The page server's settings, read from the files that the Dockerfile copies into the image, each
 * include of theirs followed to its file there: which location nginx picks for a path, by nginx's
 * own rule — an exact `=` match; else a redirect, where a prefix that passes on is the path with a
 * slash after it; else the longest prefix, kept if it is `^~`; else the first regex in file order that
 * matches; else that longest prefix. No browser and no worker's services: the plain test of
 * @playwright/test.
 */

import { readdirSync, readFileSync, statSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, test } from '@playwright/test';
import type { ListedApp } from '@/lib/apps';
import { DEFAULT_BACKEND_PORT, DEFAULT_FRONTEND_PORT } from '@/lib/consts';

interface Location {
  modifier: string;
  path: string;
  /** Its directives, each a line without its semicolon. */
  directives: string[];
}

const FRONTEND = resolve(import.meta.dirname, '..');
const REPOSITORY = resolve(FRONTEND, '../../..');

const SETTINGS = '/etc/nginx/nginx.conf';
const ROUTES = '/etc/nginx/other-apps/routes.conf';
const LIST = '/etc/nginx/other-apps/apps.json';
const PASS_ON = '/etc/nginx/snippets/pass-on.conf';
const NO_ADDRESS = '/etc/nginx/snippets/no-address.conf';
const PROXY = '/etc/nginx/snippets/proxy.conf';

/** The page server's files as the image has them, by their paths there, without their comments. */
const files = new Map<string, string>();
for (const [, from, to] of readFileSync(resolve(FRONTEND, 'Dockerfile'), 'utf8').matchAll(/^COPY (\S+) (\/etc\/nginx\/\S+)$/gm)) {
  const source = resolve(REPOSITORY, from);
  const copied = statSync(source).isDirectory()
    ? readdirSync(source).map(name => [resolve(source, name), `${to}/${name}`])
    : [[source, to]];
  for (const [path, inImage] of copied) {
    files.set(inImage, readFileSync(path, 'utf8').replace(/^\s*#.*$/gm, ''));
  }
}

function file(path: string): string {
  const text = files.get(path);
  if (text === undefined) throw new Error(`The Dockerfile copies no ${path}`);
  return text;
}

/** The directives of a text that has no block, each a line without its semicolon. */
function directives(text: string): string[] {
  return text.split(/;\s*$/m).map(line => line.trim()).filter(Boolean);
}

const settings = file(SETTINGS).replace(`include ${ROUTES};`, () => file(ROUTES));

const locations: Location[] = [...settings.matchAll(/^\s*location\s+(?:(=|\^~|~\*?)\s+)?(\S+)\s*\{([^}]*)\}/gm)].map(
  ([, modifier = '', path, body]) => ({ modifier, path, directives: directives(body) })
);

function passesOn({ directives }: Location): boolean {
  return directives.some(each => each.startsWith('proxy_pass '));
}

/** The directives of the location nginx answers the path from. */
function served(path: string): string[] {
  const exact = locations.find(each => each.modifier === '=' && each.path === path);
  if (exact) return exact.directives;

  const slashed = locations.find(each => ['', '^~'].includes(each.modifier) && each.path === `${path}/`);
  if (slashed && passesOn(slashed)) return [`return 301 ${path}/`];

  const [longest] = locations
    .filter(each => ['', '^~'].includes(each.modifier) && path.startsWith(each.path))
    .sort((a, b) => b.path.length - a.path.length);
  if (longest.modifier === '^~') return longest.directives;

  const regex = locations.find(
    each => each.modifier.startsWith('~') && new RegExp(each.path, each.modifier === '~*' ? 'i' : '').test(path)
  );
  return (regex ?? longest).directives;
}

/** The other apps as the page server's folder of them has them, for the page and for Core's backend. */
const listed = JSON.parse(file(LIST)) as (ListedApp & { client_setting?: string })[];

/** The path itself, and with each extension that a page server takes for a file of its own page. */
function withExtensions(path: string): string[] {
  const extensions = ['js', 'css', 'png', 'jpg', 'jpeg', 'gif', 'ico', 'svg', 'json', 'JSON', 'html', 'txt'];
  return [path, ...extensions.map(extension => `${path}.${extension}`)];
}

/** What a location of today's app's holds: the Service of its page server, and the one way to pass on. */
const TODAYS_APP = ['proxy_pass http://pilot', `include ${PASS_ON}`];

/** What the location of Core's own API holds: the backend beside the page server, in the one pod. */
const CORES_BACKEND = [`proxy_pass http://127.0.0.1:${DEFAULT_BACKEND_PORT}`, `include ${PROXY}`];

test.describe('The page server', () => {
  test('passes the API of today’s app on to it, whatever a path’s extension', { tag: '@platform' }, () => {
    const paths = [
      '/api/projects/',
      '/api/projects/projects',
      '/api/projects/public/auth/callback',
      '/api/projects/docs/openapi.json',
      '/api/projects/ui/sse/stream',
      ...withExtensions('/api/projects/sync/files/acme-rollout/plan'),
      ...withExtensions('/api/projects/ui/attachments/sample'),
    ];

    for (const path of paths) expect(served(path), path).toEqual(TODAYS_APP);
  });

  test('passes on every address outside the API: today’s page, each of its files and the editors', { tag: '@platform' }, () => {
    const paths = [
      '/',
      '/index.html',
      '/projects/acme-rollout/items/1',
      '/version.json',
      ...withExtensions('/assets/index-3f9a1c'),
      ...readdirSync(resolve(REPOSITORY, 'apps/projects/frontend/public')).map(name => `/${name}`),
      '/code',
      '/code/',
      ...withExtensions('/code/example-environment/stable-0123456789abcdef/static/sample'),
    ];
    expect(paths).toContain('/sw.js');

    for (const path of paths) expect(served(path), path).toEqual(TODAYS_APP);
  });

  test('passes Core’s own API on to the backend beside it, whatever a path’s extension', { tag: '@platform' }, () => {
    const paths = [
      '/api/core/',
      '/api/core/token',
      '/api/core/public/sign-in',
      '/api/core/public/auth/callback',
      '/api/core/ui/auth/login',
      '/api/core/ui/tasks/1/status',
      ...withExtensions('/api/core/docs/openapi'),
      ...withExtensions('/api/core/ui/docs/openapi'),
    ];

    for (const path of paths) expect(served(path), path).toEqual(CORES_BACKEND);

    // It hands Keycloak the address of the way back, made of the host and the scheme that the browser used.
    const proxy = directives(file(PROXY));
    expect(proxy).toContain('proxy_set_header Host $http_host');
    expect(proxy).toContain('proxy_set_header X-Forwarded-Proto $proxy_x_forwarded_proto');
    expect(settings).toMatch(
      /map \$http_x_forwarded_proto \$proxy_x_forwarded_proto \{\s*default \$http_x_forwarded_proto;\s*'' +\$scheme;\s*\}/
    );
  });

  test('leads to nothing else of the backend beside it', { tag: '@platform' }, () => {
    // What it answers outside its API (its app/api/health.py and metrics.py): a path of it is today's page's, as any other.
    const paths = ['/health/healthz', '/health/readyz', '/health/drain', '/metrics'];

    for (const path of paths) expect(served(path), path).toEqual(TODAYS_APP);
  });

  test('answers a path under /api/ that no app has with a 404 that a program can read', { tag: '@platform' }, () => {
    const paths = [
      // Without a location of its own, each is sent on to the same with a slash, at the page server's own port.
      '/api/projects',
      '/api/core',
      '/api/',
      '/api/items',
      '/api/projects-of-old',
      '/api/core-of-old',
      '/api/core.json',
      '/api/sse/stream',
      '/api/metrics',
      '/api/health/readyz',
    ];

    for (const path of paths) expect(served(path), path).toEqual([`include ${NO_ADDRESS}`]);

    const [type, answer, ...others] = directives(file(NO_ADDRESS));
    expect(others).toEqual([]);
    expect(type).toBe('default_type application/json');
    const [, status, body] = answer.match(/^return (\d+) '(.*)'$/)!;
    expect(status).toBe('404');
    expect(JSON.parse(body)).toEqual({ error: expect.any(String), details: { message: expect.any(String) } });
  });

  test('passes nothing on but by the routes to other apps, and to its own backend its API alone', { tag: '@platform' }, () => {
    expect(settings).toMatch(new RegExp(String.raw`^\s*listen ${DEFAULT_FRONTEND_PORT};$`, 'm'));

    const passing = [...files].filter(([, text]) => /^\s*proxy_pass\s/m.test(text));
    expect(passing.map(([path]) => path).sort()).toEqual([SETTINGS, ROUTES]);
    const toTheBackend = locations.filter(({ directives }) => directives.includes(CORES_BACKEND[0]));
    expect(toTheBackend).toEqual([{ modifier: '^~', path: '/api/core/', directives: CORES_BACKEND }]);
    expect(file(SETTINGS).match(/^\s*proxy_pass\s/gm)).toHaveLength(1);

    // Nor does it show a page of its own: the rest are the 404 and the health check.
    const own = locations.filter(each => !passesOn(each));
    expect(own.map(({ path }) => path).sort()).toEqual(['/api/', '/api/core', '/api/projects', '/health']);
    expect(served('/health')).toContain(String.raw`return 200 "healthy\n"`);
  });

  test('knows the apps of the list and no other: the API and the page of each is passed on to the one server', { tag: '@platform' }, () => {
    const withAnApi = locations.flatMap(({ path }) => /^\/api\/([^/]+)\/$/.exec(path)?.[1] ?? []).filter(name => name !== 'core');
    expect(withAnApi).toEqual(listed.filter(app => app.client_setting !== undefined).map(app => app.name));

    for (const { name, address, page, entries } of listed) {
      const [server] = served(`/api/${name}/ui/sample`);
      expect(server, name).toMatch(/^proxy_pass /);
      for (const path of [`${page}/`, `${page}/assets/sample.js`, `${page}${entries[0].address.slice(address.length)}/1`]) {
        expect(served(path), path).toEqual([server, `include ${PASS_ON}`]);
      }
    }
  });

  test('and no address of the page’s own, or of another app’s, is one of an app’s', { tag: '@platform' }, () => {
    const taken = ['/api', '/ui', '/health', '/profile'];
    for (const { address, page, entries } of listed) {
      expect(address).toMatch(/^\/[a-z-]+$/);
      expect(taken).not.toContain(address);
      expect(page).toMatch(/^\/ui\/[a-z-]+$/);
      for (const entry of entries) expect(`${entry.address}/`.startsWith(`${address}/`), entry.address).toBe(true);
    }
    for (const part of ['name', 'address', 'page'] as const) expect(new Set(listed.map(app => app[part])).size, part).toBe(listed.length);
  });

  test('passes on in one way: the answer as it came, and a WebSocket that is quiet for an hour', { tag: '@platform' }, () => {
    expect(directives(file(PASS_ON))).toEqual([
      `include ${PROXY}`,
      'add_header_inherit off',
      'gzip off',
      'proxy_read_timeout 1h',
      'proxy_send_timeout 1h',
      'send_timeout 1h',
    ]);

    const proxy = directives(file(PROXY));
    for (const line of [
      'proxy_http_version 1.1',
      'proxy_set_header Host $http_host',
      'proxy_set_header X-Forwarded-Proto $proxy_x_forwarded_proto',
      'proxy_set_header Upgrade $http_upgrade',
      'proxy_set_header Connection $connection_upgrade',
      'proxy_buffering off',
    ]) {
      expect(proxy).toContain(line);
    }
    expect(settings).toMatch(/^\s*client_max_body_size 50M;$/m);
  });

  test('stops within seconds, whatever is still open through it', { tag: '@platform' }, () => {
    expect(settings).toMatch(/^worker_shutdown_timeout 5s;$/m);
  });
});
