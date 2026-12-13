/**
 * One landing for every way in (F185.6): an address under a project's that names a thing of it — a
 * link of Pilot's, full or short, or one of today's addresses by id — lands where slice 073's
 * landing lands an item's address. A link's ids decide and its words are read for nothing
 * (F185.2): `items/<number>` and `inbox/<number>` name an item whichever folder its file is in, a
 * block's id the longest part before a hyphen that names one, an attachment its batch and its file.
 * What a link's path names, the server reads (POST /api/permalinks/read), once the address is gone
 * to: an address by id names its item, block and attachment as it stands and lands at once, its read
 * telling only the link. Once landed, the address bar holds the thing's full, current link, the
 * entry replaced with its state, and follows nothing done after (F185.6, F97); a link to what is
 * gone, or to nothing, is left as it stands. While an item's document shows, in its tab or on a
 * phone in its view, the bar holds the item's full link too (F185.4), its address by the item's
 * id, `documents/<id>`, giving way to the link once read. The entry says that the document shows
 * there, and Back and Forward find it so, but a reload of it, or the link opened anew, lands on the
 * timeline at the item, as the link does wherever it is followed.
 */

import { useEffect, useState } from 'react';
import { queryOptions, useQuery } from '@tanstack/react-query';
import { useLocation, useRouter, type ParsedLocation } from '@tanstack/react-router';
import { isId } from '@/hooks/use-project-address';
import { toApiError } from '@/lib/api/api-error';
import { api } from '@/lib/api/generated/client';
import type { components } from '@/lib/api/generated/types';
import { addressUnder, pathWithin } from '@/lib/project-paths';
import { queryClient } from '@/lib/query-client';

declare module '@tanstack/react-router' {
  interface HistoryState {
    /** At an item's link, the item whose document shows there, by its id. */
    itemDocument?: string;
  }
}

/** The key of the entry a reload loaded the page at, which shows no item's document. */
const RELOADED =
  (performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming | undefined)?.type === 'reload'
    ? (window.history.state as { __TSR_key?: string } | null)?.__TSR_key
    : undefined;

/** A link as the server reads it: the project its folder names, and the thing its path names there. */
type Permalink = components['schemas']['PermalinksSchema.7c55d22.PermalinkSchema'];

const ITEMS = ['/_shell/projects/$address/items/$itemId', '/_shell/projects/$address/inbox/$itemId'];
const BLOCKS = ['/_shell/projects/$address/items/$itemId/blocks/$blockId', '/_shell/projects/$address/inbox/$itemId/blocks/$blockId'];
const ITEM_ATTACHMENT = '/_shell/projects/$address/items/$itemId/attachments/$attachmentId';
const DOCUMENT = '/_shell/projects/$address/documents/$documentId';
const ATTACHMENT = '/_shell/projects/$address/attachments/$';
export const DRAFT_BLOCK = '/_shell/projects/$address/project/blocks/$blockId';
const PROJECT_DOCUMENT = '/_shell/projects/$address/project-document';

/** The routes whose address names a thing that a landing reads: the rest are a thing's link as they stand. */
const THINGS = new Set([...ITEMS, ...BLOCKS, ITEM_ATTACHMENT, ATTACHMENT, DRAFT_BLOCK, PROJECT_DOCUMENT, DOCUMENT]);

/** A path within the project as a link's path writes it, its escapes as a URL makes them: the key it is read under. */
const asLinked = (path: string) => new URL(path, 'http://link/').pathname.slice(1);

/** What the link of the project's address `path` names, read under the project's id, whichever address names the project. */
function landingQuery(projectId: string, address: string, path: string) {
  return queryOptions({
    queryKey: ['postPermalinksRead', projectId, asLinked(path)],
    queryFn: async (): Promise<Permalink> => {
      const link = new URL(addressUnder(address, path), window.location.origin).href;
      const { data, error, response } = await api.POST('/api/permalinks/read', { body: { links: [link] } });
      if (error !== undefined) throw toApiError(error, response.status);
      return data.links[0]!;
    },
  });
}

/** The read of what the project's address `path` names, into the page's cache, for its route's loader. */
export const readLanding = (projectId: string, address: string, path: string): Promise<Permalink> =>
  queryClient.ensureQueryData(landingQuery(projectId, address, path));

/** What an address of the project lands on: its item and the item's block, its attachment, an ask of the draft, an item's document. */
interface Landing {
  itemId?: string;
  blockId?: string;
  attachmentId?: string;
  /** An ask of the draft's `project.md`, by its local id. */
  draftBlock?: string;
  /** The item whose document shows, by its id: at the document's address, and at the item's link where the entry says so. */
  document?: string;
  /** A link's read is under way, which says what it lands on. */
  pending: boolean;
  /** What the address names as read, once read; none for an address that names no thing. */
  read: Permalink | undefined;
}

interface Params {
  itemId?: string;
  documentId?: string;
  blockId?: string;
  attachmentId?: string;
  _splat?: string;
}

/**
 * Where the project's address `path`, at the route `route` with its params, lands; `shown` the item
 * whose document its entry says shows (`useItemDocument`).
 */
export function useLanding(projectId: string, address: string, route: string, path: string, params: Params, shown: string | undefined): Landing {
  const named = THINGS.has(route);
  const { data, isError } = useQuery({ ...landingQuery(projectId, address, path), enabled: named });
  const read = named ? data : undefined;
  const { itemId, blockId, attachmentId, documentId, _splat: splat } = params;
  // An item's document shows at once, its read telling only the item's link.
  if (route === DOCUMENT) return { document: documentId, pending: false, read };
  if (shown !== undefined && ITEMS.includes(route)) return { document: shown, pending: false, read };
  // Today's addresses, by id.
  if (itemId !== undefined && isId(itemId)) return { itemId, blockId, attachmentId, pending: false, read };
  if (route === ATTACHMENT && isId(splat!)) return { attachmentId: splat, pending: false, read };
  if (!named) return { itemId, blockId, attachmentId, pending: false, read };
  if (read === undefined) return { pending: !isError, read };
  const thing = read.thing;
  if (thing === null || thing.gone) return { pending: false, read };
  switch (thing.kind) {
    case 'item':
      return { itemId: thing.item!.id, pending: false, read };
    case 'block':
      return thing.item === null
        ? { draftBlock: thing.block!.id, pending: false, read }
        : { itemId: thing.item.id, blockId: thing.block!.id, pending: false, read };
    case 'attachment':
      return { attachmentId: thing.attachment!.id, pending: false, read };
    // Their routes open the project's own documents; none of the routes read names the project, a task or a note.
    case 'document':
    case 'project':
    case 'task':
    case 'note':
      return { pending: false, read };
    default: {
      const unhandled: never = thing.kind;
      return unhandled;
    }
  }
}

/**
 * Once the project's address `path` has landed, `ready` once what shows at it is settled, the bar
 * holds the full, current link of what it names, the browser's entry replaced and its state kept,
 * where the entry is still at the address: the router takes a new location before the matches it
 * draws. The read is put under the link's own path, which the landing there reads at once, so
 * that the same thing stays landed on. The entry says whether an item's document shows at the link.
 */
export function useLinkInBar(projectId: string, address: string, path: string, landing: Landing, ready: boolean): void {
  const router = useRouter();
  const at = useLocation({ select: (location) => location.href });
  const { read, document } = landing;
  useEffect(() => {
    const thing = read?.thing;
    if (!ready || thing === undefined || thing === null || thing.gone) return;
    const { pathname, search, hash, state } = router.history.location;
    const to = new URL(thing.link).pathname;
    const shown = new URL(pathname, window.location.origin).pathname;
    if (shown !== new URL(addressUnder(address, path), window.location.origin).pathname || to === shown) return;
    queryClient.setQueryData(landingQuery(projectId, address, pathWithin(to)).queryKey, { ...read!, link: thing.link });
    router.history.replace(`${to}${search}${hash}`, { ...state, itemDocument: document });
  }, [ready, read, document, at, path, projectId, address, router]);
}

/** The item whose document the entry `state` says shows, unless a reload loaded the page at it. */
const documentIn = (state: ParsedLocation['state']): string | undefined => (state.__TSR_key === RELOADED ? undefined : state.itemDocument);

/**
 * The item whose document shows at the project's address `at`, the matches' own, as its entry
 * says: the router takes a new location before the matches it draws, and until then the one before
 * holds.
 */
export function useItemDocument(at: string): string | undefined {
  const location = useLocation();
  const settled = location.pathname === at;
  const now = settled ? documentIn(location.state) : undefined;
  const [held, hold] = useState(now);
  if (settled && now !== held) hold(now);
  return settled ? now : held;
}
