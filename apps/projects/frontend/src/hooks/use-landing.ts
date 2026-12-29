/**
 * One landing for every way in (F185.6): an address under a project's that names a thing of it — a
 * link of Pilot's, full or short, or an address by id, the link's alias — lands where slice 073's
 * landing lands an item's address. A link's ids decide and its words are read for nothing
 * (F185.2): `items/<number>` and `inbox/<number>` name an item whichever folder its file is in, a
 * block's id the longest part before a hyphen that names one, an attachment its batch and its file.
 * What a link's path names, the server reads (POST /api/projects/ui/permalinks/read), once the
 * address is gone
 * to: an address by id names its item, block and attachment as it stands and lands at once, its read
 * telling only the link. A plan task's link lands in the plan at its step, a plan note's under its
 * step or, the plan's own, in the head's notes (`use-plan-place.ts`). Once landed, the address bar
 * holds the thing's full, current link, the entry replaced with its state, and follows nothing done
 * after (F185.6, F97). A link to what is gone — a removed task, a struck note, an ask the draft
 * dropped — opens the plan or the draft, and a toast in the destructive colour says it is gone; one
 * that names nothing says so (F186.5), an address by id the timeline's (`timeline.tsx`); either is
 * left in the bar as it stands. A press lands again each time, its entry marked with it
 * (`use-reached.ts`). While an item's document shows, in its tab or on a phone in its view, the bar
 * holds the item's full link too (F185.4), its address by the item's id, `documents/<id>`, giving
 * way to the link once read, and the address of the box of Pilot's questions to its writer,
 * `documents/<id>/clarification`, once the document is read too, which draws the box and goes to
 * it. The entry says that the document shows there, and Back and Forward find it so, but a reload
 * of it, or the link opened anew, lands on the timeline at the item, as the link does wherever it
 * is followed. An attachment opened from its document keeps its address by id in the bar.
 */

import { useEffect, useState } from 'react';
import { queryOptions, useQuery } from '@tanstack/react-query';
import { useLocation, useRouter, type ParsedLocation } from '@tanstack/react-router';
import type { PlanLanding, PlanPlace } from '@/hooks/use-plan-place';
import { isId } from '@/hooks/use-project-address';
import { useReached } from '@/hooks/use-reached';
import { useToast } from '@/hooks/use-toast';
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
export const CLARIFICATION = '/_shell/projects/$address/documents/$documentId/clarification';
const ATTACHMENT = '/_shell/projects/$address/attachments/$';
export const DRAFT_BLOCK = '/_shell/projects/$address/project/blocks/$blockId';
const PROJECT_DOCUMENT = '/_shell/projects/$address/project-document';
const TASK = '/_shell/projects/$address/plan/$taskId';
const NOTE = '/_shell/projects/$address/plan/notes/$noteId';

/** The routes whose address names a thing that a landing reads: the rest are a thing's link as they stand. */
const THINGS = new Set([...ITEMS, ...BLOCKS, ITEM_ATTACHMENT, ATTACHMENT, DRAFT_BLOCK, PROJECT_DOCUMENT, DOCUMENT, CLARIFICATION, TASK, NOTE]);

/** What the toast says of what a link names, gone or never there (the mockup's `GONE`). */
export const GONE = {
  item: 'That item is not on the project’s timeline',
  block: 'That block is no longer in its document',
  task: 'That task is no longer in the plan',
  note: 'That note is gone: it was struck from the plan',
  attachment: 'That attachment is not in the project',
  document: 'That document is not in the project',
} as const;

/** The plan alone, which a link to what is gone from it opens. */
const PLAN: PlanPlace = { step: null, note: null };

/** A path within the project as a link's path writes it, its escapes as a URL makes them: the key it is read under. */
const asLinked = (path: string) => new URL(path, 'http://link/').pathname.slice(1);

/** The key of a landing's read, before the project's id and the path. */
export const LANDING = 'postPermalinksRead';

/**
 * What the link of the project's address `path` names, read under the project's id, whichever
 * address names the project: read as the address is gone to. While its landing shows, no event,
 * focus or reconnect reads it again, a project's change only marking it for the next time the
 * address is gone to; the page's own writes read it again, as they read every query
 * (`READ_AFTER_A_WRITE`).
 */
function landingQuery(projectId: string, address: string, path: string) {
  return queryOptions({
    queryKey: [LANDING, projectId, asLinked(path)],
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    queryFn: async (): Promise<Permalink> => {
      const link = new URL(addressUnder(address, path), window.location.origin).href;
      const { data, error, response } = await api.POST('/api/projects/ui/permalinks/read', { body: { links: [link] } });
      if (error !== undefined) throw toApiError(error, response.status);
      return data.links[0]!;
    },
  });
}

/**
 * The read of what the project's address `path` names, into the page's cache, for its route's
 * loader: read again where the project changed since it was read (`use-project-events.ts`).
 */
export const readLanding = (projectId: string, address: string, path: string): Promise<Permalink> =>
  queryClient.fetchQuery(landingQuery(projectId, address, path));

/** What an address of the project lands on: its item and the item's block, its attachment, an ask of the draft, an item's document. */
interface Landing {
  itemId?: string;
  blockId?: string;
  attachmentId?: string;
  /** An ask of the draft's `project.md`, by its local id. */
  draftBlock?: string;
  /** The item whose document shows, by its id: at the document's address, and at the item's link where the entry says so. */
  document?: string;
  /** Where in the plan it lands: a task's row, a note, or the plan alone for what is gone from it. */
  plan?: PlanPlace;
  /** What the toast says where it names what is gone, or nothing. */
  gone?: string;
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

/** What a link of the route `route` that names nothing lands on: the plan or the draft its path is in, and the toast. */
function nothingAt(route: string, blockId: string | undefined): Omit<Landing, 'pending' | 'read'> {
  if (route === TASK) return { plan: PLAN, gone: GONE.task };
  if (route === NOTE) return { plan: PLAN, gone: GONE.note };
  if (route === DRAFT_BLOCK) return { draftBlock: blockId, gone: GONE.block };
  if (ITEMS.includes(route)) return { gone: GONE.item };
  if (BLOCKS.includes(route)) return { gone: GONE.block };
  if (route === ATTACHMENT || route === ITEM_ATTACHMENT) return { gone: GONE.attachment };
  return { gone: GONE.document };
}

/**
 * Where the project's address `path`, at the route `route` with its params, lands; `shown` the item
 * whose document its entry says shows (`useItemDocument`).
 */
export function useLanding(projectId: string, address: string, route: string, path: string, params: Params, shown: string | undefined): Landing {
  const named = THINGS.has(route);
  const { data, isError } = useQuery({ ...landingQuery(projectId, address, path), enabled: named });
  return landingAt(route, params, shown, named ? data : undefined, isError);
}

/**
 * Where an address at the route `route` with its params lands, `shown` as `useLanding` has it: by
 * what the server read of it, `read`, none until it has and for an address that names no thing, and
 * whether that read failed.
 */
export function landingAt(route: string, params: Params, shown: string | undefined, read: Permalink | undefined, failed: boolean): Landing {
  const { itemId, blockId, attachmentId, documentId, _splat: splat } = params;
  // An item's document shows at once, at its box too, its read telling only the item's link.
  if (route === DOCUMENT || route === CLARIFICATION) return { document: documentId, pending: false, read };
  if (shown !== undefined && ITEMS.includes(route)) return { document: shown, pending: false, read };
  // An address by id, a link's alias (F97).
  if (itemId !== undefined && isId(itemId)) return { itemId, blockId, attachmentId, pending: false, read };
  if (route === ATTACHMENT && isId(splat!)) return { attachmentId: splat, pending: false, read };
  if (!THINGS.has(route)) return { itemId, blockId, attachmentId, pending: false, read };
  if (read === undefined) return { pending: !failed, read };
  const thing = read.thing;
  if (thing === null) return { ...nothingAt(route, blockId), pending: false, read };
  switch (thing.kind) {
    case 'item':
      return { itemId: thing.item!.id, pending: false, read };
    case 'block':
      // Only an ask the draft dropped is gone: its draft opens, the ask in it gone to nowhere.
      if (thing.gone) return { draftBlock: thing.block!.id, gone: GONE.block, pending: false, read };
      return thing.item === null
        ? { draftBlock: thing.block!.id, pending: false, read }
        : { itemId: thing.item.id, blockId: thing.block!.id, pending: false, read };
    case 'attachment':
      return { attachmentId: thing.attachment!.id, pending: false, read };
    case 'task':
      return thing.gone ? { plan: PLAN, gone: GONE.task, pending: false, read } : { plan: { step: thing.task!.id, note: null }, pending: false, read };
    case 'note':
      return thing.gone
        ? { plan: PLAN, gone: GONE.note, pending: false, read }
        : { plan: { step: thing.note!.step, note: thing.note!.id }, pending: false, read };
    // Their routes open the project's own documents; none of the routes read names the project.
    case 'document':
    case 'project':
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
 * draws. The state has the name a phone's view keeps its scroll by (`use-phone-tab.ts`). The read is
 * put under the link's own path, which the landing there reads at once, so that the same thing stays
 * landed on. The entry says whether an item's document shows at the link.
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

/**
 * Where in the plan `landing`, at the project's address `path` and its entry's press `press`, goes:
 * a found task or note named by itself, which the bar's rewrite keeps, and the plan for what is gone
 * by the address.
 */
export function planLandingOf(landing: Landing, path: string, press: number | undefined): PlanLanding | null {
  const { plan, gone } = landing;
  if (plan === undefined) return null;
  return { place: plan, key: gone === undefined ? `${plan.step} ${plan.note}` : path, press };
}

/** The toast the last landing on what is gone showed: one at a time, a landing's taking the last's place. */
let goneToast: string | null = null;

/** Says in a toast, in the destructive colour, that what a landing's address names is gone, or nothing (F185.6, F186.5). */
export function useSayGone(): (words: string) => void {
  const { showError, removeToast } = useToast();
  return (words) => {
    if (goneToast !== null) removeToast(goneToast);
    goneToast = showError(words);
  };
}

/**
 * The toast that what the project's address `path` names is gone, or nothing, `gone` its words, at
 * its entry's press `press`: once, again once the address has named another and come back, and
 * again at a later press.
 */
export function useGoneToast(gone: string | undefined, path: string, press: number | undefined): void {
  const say = useSayGone();
  const said = useReached();
  useEffect(() => {
    const key = gone === undefined ? null : path;
    if (said.has(key, press)) return;
    said.set(key, press);
    if (gone !== undefined) say(gone);
  });
}

/** The item whose document the entry `state` says shows, unless a reload loaded the page at it. */
const documentIn = (state: ParsedLocation['state']): string | undefined => (state.__TSR_key === RELOADED ? undefined : state.itemDocument);

/**
 * What `of` reads of the entry at the project's address `at`, the matches' own: the router takes a
 * new location before the matches it draws, and until then the one before holds.
 */
function useEntryAt<T>(at: string, of: (state: ParsedLocation['state']) => T | undefined): T | undefined {
  const location = useLocation();
  const settled = location.pathname === at;
  const now = settled ? of(location.state) : undefined;
  const [held, hold] = useState(now);
  if (settled && now !== held) hold(now);
  return settled ? now : held;
}

/** The item whose document shows at the project's address `at`, as its entry says. */
export const useItemDocument = (at: string): string | undefined => useEntryAt(at, documentIn);

/** The press that went to the project's address `at`, as its entry says (`use-reached.ts`). */
export const usePressAt = (at: string): number | undefined => useEntryAt(at, (state) => state.press);
