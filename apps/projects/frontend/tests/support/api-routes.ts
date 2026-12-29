/**
 * The routes of the API, by the description the backend commits (openapi-cache/openapi.json), which a test of the
 * backend's holds to them. An address that has moved answers `404`, as a thing that is gone does, and a look at the
 * page's requests for one at such an address finds none. So every request a page makes to the API is held to the
 * routes (route-guard.ts), and a spec that says one was not made, or that holds or picks the page's
 * requests by their path, takes the path from `apiPath()`, which throws where no route has it.
 */

import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import type { Request } from '@playwright/test';

interface Description {
  paths: Record<string, Record<string, { parameters?: { name: string; in: string; schema: { type: string; format?: string } }[] }>>;
}

interface Route {
  method: string;
  /** Each part of the path between its slashes: its text, or what a parameter there takes. */
  parts: (string | RegExp)[];
  /** Whether the last part takes the rest of the path, its slashes with it. */
  open: boolean;
}

const DESCRIPTION = resolve(import.meta.dirname, '../../openapi-cache/openapi.json');

const ANY = /^.+$/;

/** What a parameter of a path takes by its format, where that is not any text: an id that is none has no route. */
const FORMATS: Record<string, RegExp> = {
  uuid: /^[\da-f]{8}(-[\da-f]{4}){3}-[\da-f]{12}$/i,
  int32: /^\d+$/,
};

let read: Route[] | undefined;

function routes(): Route[] {
  read ??= Object.entries((JSON.parse(readFileSync(DESCRIPTION, 'utf8')) as Description).paths).flatMap(([path, operations]) =>
    Object.entries(operations).map(([method, { parameters = [] }]) => {
      const formats = new Map(parameters.filter((each) => each.in === 'path').map(({ name, schema }) => [`{${name}}`, schema.format ?? '']));
      const parts = path.split('/');
      return {
        method: method.toUpperCase(),
        parts: parts.map((part) => (formats.has(part) ? (FORMATS[formats.get(part)!] ?? ANY) : part)),
        open: formats.get(parts.at(-1)!) === 'path',
      };
    }),
  );
  return read;
}

/** Whether `route` takes `path`, `*` in it standing for any one part. */
function takes({ parts, open }: Route, path: string): boolean {
  const asked = path.split('/');
  if (open ? asked.length < parts.length : asked.length !== parts.length) return false;
  return parts.every((part, at) => asked[at] === '*' || (typeof part === 'string' ? asked[at] === part : part.test(asked[at])));
}

/** Whether the API has a route for a request of `method` to `path`. */
export function isRouted(method: string, path: string): boolean {
  return routes().some((route) => route.method === method && takes(route, path));
}

/** `path`, an address of the API's, `*` in it standing for any one part. Throws where no route has it. */
export function apiPath(path: string): string {
  if (!routes().some((route) => takes(route, path))) throw new Error(`No route of the API has ${path}`);
  return path;
}

/** What `path` has where `under`, an address of the API's, has its `*`, one for each; null where it is no such address. Throws where no route has `under`. */
export function apiParts(under: string): (path: string) => string[] | null {
  const parts = apiPath(under).split('/');
  return (path) => {
    const asked = path.split('/');
    if (asked.length !== parts.length || !parts.every((part, at) => part === '*' || part === asked[at])) return null;
    return asked.filter((_, at) => parts[at] === '*');
  };
}

/** Whether a request is one to `path`, whatever it asks there. Throws, before it is asked of any, where no route has the path. */
export function isRequestTo(path: string): (request: Request) => boolean {
  const pathname = apiPath(path);
  return (request) => new URL(request.url()).pathname === pathname;
}
