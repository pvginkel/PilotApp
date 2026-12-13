/**
 * What a link of Pilot's own names, as the server reads it (POST /api/permalinks/read, F186): the
 * project its folder names and the thing its path names there, of any project. Every link the page
 * draws in one moment is read in one request, each kept under its own key, so that a text's links,
 * and every text's on the screen, cost one read; a change to its project reads it again
 * (use-project-events.ts).
 */

import { useQueries, useQuery } from '@tanstack/react-query';
import { toApiError } from '@/lib/api/api-error';
import { api } from '@/lib/api/generated/client';
import type { components } from '@/lib/api/generated/types';
import { ownLinksIn } from '@/lib/permalinks';

/** A link as read: the project its folder names, and the thing its path names there, null where it names none. */
export type Permalink = components['schemas']['PermalinksSchema.7c55d22.PermalinkSchema'];
export type Thing = components['schemas']['PermalinksSchema.7c55d22.PermalinkThingSchema'];

/** The key every link's read is kept under, the link after it. */
export const PERMALINK = 'permalink';

/** The most links one read takes (the server's `LINKS_MAX`). */
const LINKS_MAX = 500;

/** The longest link a read takes (the server's `LINK_MAX_LENGTH`), which refuses the whole read over one longer. */
const LINK_MAX_LENGTH = 2048;

/** Whether `link` is asked at all: a longer one stays as written, and never fails the read of the links asked with it. */
const readable = (link: string) => link.length <= LINK_MAX_LENGTH;

interface Asked {
  promise: Promise<Permalink>;
  resolve: (read: Permalink) => void;
  reject: (error: unknown) => void;
}

/** The links asked for since the last read went, each once. */
let asked: Map<string, Asked> | null = null;

function ask(link: string): Promise<Permalink> {
  if (asked === null) {
    asked = new Map();
    // After every query of the render that asked first has asked too.
    setTimeout(readAsked);
  }
  let one = asked.get(link);
  if (one === undefined) {
    let resolve!: Asked['resolve'];
    let reject!: Asked['reject'];
    const promise = new Promise<Permalink>((done, failed) => {
      resolve = done;
      reject = failed;
    });
    one = { promise, resolve, reject };
    asked.set(link, one);
  }
  return one.promise;
}

function readAsked(): void {
  const reading = [...asked!];
  asked = null;
  for (let start = 0; start < reading.length; start += LINKS_MAX) {
    const part = reading.slice(start, start + LINKS_MAX);
    api
      .POST('/api/permalinks/read', { body: { links: part.map(([link]) => link) } })
      .then(({ data, error, response }) => {
        if (error !== undefined) throw toApiError(error, response.status);
        part.forEach(([, one], index) => one.resolve(data.links[index]!));
      })
      .catch((error: unknown) => part.forEach(([, one]) => one.reject(error)));
  }
}

/** What `link`, a link of Pilot's own, names; nothing for none, and until it is read. */
export function usePermalink(link: string | null): Permalink | undefined {
  const { data } = useQuery({
    queryKey: [PERMALINK, link],
    queryFn: () => ask(link!),
    enabled: link !== null && readable(link),
  });
  return data;
}

/**
 * `text` with each link of Pilot's own in it as the full one, the thing's current link, the form a
 * copy hands out (F185.4); one not read yet, or naming nothing, as written.
 */
export function useFullLinks(text: string): string {
  const pieces = ownLinksIn(text);
  const reads = useQueries({
    queries: pieces
      .filter((piece) => piece.own)
      .map(({ text: link }) => ({ queryKey: [PERMALINK, link], queryFn: () => ask(link), enabled: readable(link) })),
  });
  let read = 0;
  return pieces.map((piece) => (piece.own ? (reads[read++]!.data?.thing?.link ?? piece.text) : piece.text)).join('');
}
