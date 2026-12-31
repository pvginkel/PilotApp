/**
 * The production image's nginx.conf, read from the file the Dockerfile copies: which location
 * nginx picks for a path, by nginx's own rule — an exact `=` match; else the longest prefix,
 * kept if it is `^~`; else the first regex in file order that matches; else that longest
 * prefix. A regex location in front of /api/ answers its paths from the static root.
 */

import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, test } from 'vitest';

interface Directive {
  name: string;
  args: string[];
  block: Directive[];
}

const FRONTEND = join(import.meta.dirname, '..');

function tokenize(text: string): string[] {
  const tokens: string[] = [];
  let i = 0;
  while (i < text.length) {
    const c = text[i];
    if (/\s/.test(c)) {
      i++;
    } else if (c === '#') {
      while (i < text.length && text[i] !== '\n') i++;
    } else if (c === '{' || c === '}' || c === ';') {
      tokens.push(c);
      i++;
    } else if (c === '"' || c === "'") {
      let j = i + 1;
      while (text[j] !== c) {
        if (j >= text.length) {
          throw new Error(`nginx.conf: the ${c} quote at offset ${i} is never closed`);
        }
        j += text[j] === '\\' ? 2 : 1;
      }
      tokens.push(text.slice(i + 1, j));
      i = j + 1;
    } else {
      let j = i;
      while (j < text.length && !/[\s{};]/.test(text[j])) j++;
      tokens.push(text.slice(i, j));
      i = j;
    }
  }
  return tokens;
}

function parse(tokens: string[]): Directive[] {
  let i = 0;
  function block(): Directive[] {
    const directives: Directive[] = [];
    while (i < tokens.length && tokens[i] !== '}') {
      const words: string[] = [];
      while (tokens[i] !== ';' && tokens[i] !== '{') {
        if (i >= tokens.length) {
          throw new Error(`nginx.conf: '${words.join(' ')}' ends without a ';' or a '{'`);
        }
        words.push(tokens[i++]);
      }
      const [name, ...args] = words;
      if (tokens[i++] === '{') {
        directives.push({ name, args, block: block() });
        i++;
      } else {
        directives.push({ name, args, block: [] });
      }
    }
    return directives;
  }
  return block();
}

function only(directives: Directive[], name: string): Directive {
  const found = directives.filter(d => d.name === name);
  if (found.length !== 1) throw new Error(`nginx.conf has ${found.length} ${name} blocks, not one`);
  return found[0];
}

const http = only(parse(tokenize(readFileSync(join(FRONTEND, 'nginx.conf'), 'utf8'))), 'http');
const server = only(http.block, 'server');
const locations = server.block.filter(d => d.name === 'location');
const snippet = parse(tokenize(readFileSync(join(FRONTEND, 'snippets/proxy.conf'), 'utf8')));

function location(path: string): Directive {
  const exact = locations.find(l => l.args[0] === '=' && l.args[1] === path);
  if (exact) return exact;

  const prefixes = locations
    .filter(l => l.args.length === 1 || l.args[0] === '^~')
    .filter(l => path.startsWith(l.args[l.args.length - 1]));
  const longest = prefixes.sort(
    (a, b) => b.args[b.args.length - 1].length - a.args[a.args.length - 1].length
  )[0];
  if (longest?.args[0] === '^~') return longest;

  const regex = locations.find(
    l =>
      (l.args[0] === '~' || l.args[0] === '~*') &&
      new RegExp(l.args[1], l.args[0] === '~*' ? 'i' : '').test(path)
  );
  return regex ?? longest;
}

function values(l: Directive, name: string): string[][] {
  return l.block.filter(d => d.name === name).map(d => d.args);
}

describe('The production nginx', () => {
  test('proxies every path under /api/ to the backend, whatever its extension', () => {
    const paths = [
      '/api/projects/sync/files/reference.json',
      '/api/projects/sync/files/acme-rollout/plan.json',
      '/api/projects/sync/files/acme-rollout/timeline.json',
      '/api/projects/sync/files/draft-3/plan.json',
      '/api/projects/sync/files/acme-rollout/items/1-kick-off.md',
      '/api/projects/ui/sse/stream',
      // No route has these: the backend answers them, with its 404, and never the page.
      '/api/projects',
      '/api/none.json',
      ...['js', 'css', 'png', 'jpg', 'jpeg', 'gif', 'ico', 'svg', 'JSON', 'html', 'txt'].map(
        extension => `/api/projects/ui/attachments/sample.${extension}`
      ),
    ];

    for (const path of paths) {
      expect(values(location(path), 'proxy_pass'), path).toEqual([['http://127.0.0.1:3501']]);
    }
  });

  test('gives the external API’s calls on conversations and the dashboard’s digest and words 300 seconds, and leaves every other address of the backend nginx’s own 60', () => {
    const conversations = '/api/projects/pilot-conversations';
    const conversation = `${conversations}/7d0f5a8e-3c1b-4f62-9a47-0b1c2d3e4f50`;
    const digest = '/api/projects/dashboard/digest';
    const words = '/api/projects/dashboard/words';
    const paths = [
      conversations,
      conversation,
      ...['messages', 'response', 'interrupt', 'end'].map(call => `${conversation}/${call}`),
      digest,
      words,
    ];

    for (const path of paths) {
      const calls = location(path);
      expect(values(calls, 'proxy_pass'), path).toEqual([['http://127.0.0.1:3501']]);
      expect(values(calls, 'include'), path).toEqual([['/etc/nginx/snippets/proxy.conf']]);
      expect(values(calls, 'proxy_read_timeout'), path).toEqual([['300s']]);
    }

    // Those that set it, the editors' among them, and nothing that a location takes it from. The
    // dashboard's are each one address: the others under /dashboard/ keep the 60.
    const setting = locations.filter(l => values(l, 'proxy_read_timeout').length > 0);
    expect(setting.map(l => l.args)).toEqual([
      ['^~', conversations],
      ['=', digest],
      ['=', words],
      ['^~', '/code/'],
    ]);
    for (const outer of [http.block, server.block, snippet]) {
      expect(outer.map(d => d.name)).not.toContain('proxy_read_timeout');
    }
  });

  test('forwards no path under /tools/, the worker’s tool routes, to the backend, whatever its extension', () => {
    const paths = [
      '/tools/pilot-work/documents',
      '/tools/pilot-work/attachments',
      ...['js', 'css', 'png', 'jpg', 'jpeg', 'gif', 'ico', 'svg', 'json', 'JSON', 'html', 'txt'].map(
        extension => `/tools/pilot-work/documents.${extension}`
      ),
    ];

    for (const path of paths) {
      expect(values(location(path), 'proxy_pass'), path).toEqual([]);
    }
  });

  test('hands every path under /code/ to the editors’ proxy, whatever its extension, with no header of its own', () => {
    const version = '/code/example-environment/stable-0123456789abcdef';
    const paths = [
      '/code/',
      '/code/example-environment',
      '/code/example-environment/',
      version,
      ...['js', 'css', 'png', 'jpg', 'jpeg', 'gif', 'ico', 'svg', 'json', 'JSON', 'html', 'ttf'].map(
        extension => `${version}/static/sample.${extension}`
      ),
    ];

    for (const path of paths) {
      const editors = location(path);
      expect(values(editors, 'proxy_pass'), path).toEqual([['http://127.0.0.1:3504']]);
      // The browser's host, the upgrade headers and no buffering.
      expect(values(editors, 'include'), path).toEqual([['/etc/nginx/snippets/proxy.conf']]);
      for (const timeout of ['proxy_read_timeout', 'proxy_send_timeout', 'send_timeout']) {
        expect(values(editors, timeout), `${path}: ${timeout}`).toEqual([['1h']]);
      }
      // One add_header of its own keeps the server's off, and nginx sends none that is empty.
      const headers = values(editors, 'add_header');
      expect(headers, path).not.toHaveLength(0);
      expect(headers.map(([, value]) => value), path).toEqual(headers.map(() => ''));
      expect(values(editors, 'gzip'), path).toEqual([]);
    }
    // Without a location of its own, nginx answers it with a redirect to /code/ at its own port.
    expect(location('/code').args).toEqual(['=', '/code']);
    expect(values(location('/code'), 'proxy_pass')).toEqual([]);
    // Handed on to /index.html's own location, whose headers keep the page out of the cache.
    expect(values(location('/code'), 'try_files')).toEqual([['$uri', '/index.html']]);
  });

  test('proxies with the browser’s host, the upgrade headers and no buffering', () => {
    const set = snippet.filter(d => d.name === 'proxy_set_header').map(d => d.args);

    expect(set).toContainEqual(['Host', '$http_host']);
    expect(set).toContainEqual(['Upgrade', '$http_upgrade']);
    expect(set).toContainEqual(['Connection', '$connection_upgrade']);
    expect(only(snippet, 'proxy_http_version').args).toEqual(['1.1']);
    expect(only(snippet, 'proxy_buffering').args).toEqual(['off']);
  });

  test('has the browser revalidate every file of the root', () => {
    const files = readdirSync(join(FRONTEND, 'public'));

    expect(files).not.toHaveLength(0);
    for (const file of files) {
      expect(values(location(`/${file}`), 'add_header'), file).toEqual([
        ['Cache-Control', 'no-cache'],
      ]);
    }
  });

  test("caches the build's hashed assets for a year", () => {
    for (const path of ['/assets/index-3f9a1c.js', '/assets/index-3f9a1c.css']) {
      const assets = location(path);
      expect(values(assets, 'expires'), path).toEqual([['1y']]);
      expect(values(assets, 'add_header'), path).toEqual([
        ['Cache-Control', 'public, immutable'],
      ]);
    }
  });

  test('answers the SPA, its index and the health check from their own locations', () => {
    expect(values(location('/projects/acme-rollout'), 'try_files')).toEqual([
      ['$uri', '$uri/', '/index.html'],
    ]);
    expect(location('/index.html').args).toEqual(['=', '/index.html']);
    expect(values(location('/health'), 'return')).toEqual([['200', 'healthy\\n']]);
  });
});
