/**
 * A link of Pilot's own in text (F185, F186): an address on this stage, under `/projects/`, which the
 * server reads back into the thing it names (POST /api/projects/ui/permalinks/read). A link is found
 * in plain text as the server finds one, up to a space, a bracket or a quote, the stop of the
 * sentence it ends left off; any other site's, another stage's among them, is an ordinary link
 * (F186.6). Nothing that is no link — a card, a commit, a slice number, a run's own id — is read as
 * one (F186.7).
 */

import type { Permalink, Thing } from '@/hooks/use-permalink';
import { screenInBar, screenOf } from '@/lib/screens';

/** A link written in text: up to a space, a bracket or a quote. */
const LINK_IN_TEXT = /https?:\/\/[^\s<>()[\]"'`]+/g;
/** The stop of the sentence a link in text ends, and the marks around it, which are no part of it. */
const SENTENCE_STOP = /[.,;:!?*_~]+$/;
/** A link's words that are an id alone, the brain's short form: `D2`, `t5`, `n64`, `271`, `items/271`. */
const BARE = /^(?:(?:items|inbox)\/)?[A-Za-z]{0,2}\d+$/;
/** What a cut name's end drops before its "…": spaces and punctuation. */
const NAME_END = /[\s.,;:!?'"“”‘’()[\]\-–—·…]+$/u;

/** A name's length wherever a link is drawn as it, and in the composer's chip (F186.3, F44.1). */
export const NAME = 80;
export const CHIP_NAME = 40;

/** The longest link a read takes (the server's `LINK_MAX_LENGTH`), which refuses the whole read over one longer. */
const LINK_MAX_LENGTH = 2048;

/** A Project Document's path, its file's with `.md` dropped (F185.1). */
const ROLE_PATHS: Record<NonNullable<Thing['role']>, string> = { draft: 'project', handbook: 'handbook', journal: 'journal' };

/** A link as written in text, the stop of the sentence it ends left off. */
export const trimLink = (link: string) => link.replace(SENTENCE_STOP, '');

/**
 * Whether `href` is a link of this stage's to a project or a thing of one, its path one the page can
 * read: a link of Pilot's own. A path whose escapes do not decode names nothing and goes nowhere in
 * the page, so it is any other link, and so is one to Chat or the dashboard, which are under
 * `/projects/` too and are no project.
 */
export function isOwn(href: string): boolean {
  let url: URL;
  try {
    url = new URL(href);
  } catch {
    return false;
  }
  return url.origin === window.location.origin && /^\/projects\/[^/]+/.test(url.pathname) && screenInBar(url.pathname) === 'projects' && decodes(url.pathname);
}

function decodes(path: string): boolean {
  try {
    decodeURIComponent(path);
    return true;
  } catch (error) {
    if (error instanceof URIError) return false;
    throw error;
  }
}

/** The link of Pilot's own that `href` is in the prose of `document`, by its link: as written, or a block of the document's. */
export function ownOf(href: string, document: string | null): string | null {
  // A fragment naming a block is its id alone, and names no screen: `#dash` and `#dash/<state>` are the dashboard's.
  if (/^#[^/#]+$/.test(href) && screenOf(href) === 'projects' && document !== null) return `${document}/blocks/${href.slice(1)}`;
  return isOwn(href) ? href : null;
}

/** Whether the server is asked what `link` names: a longer one stays as written, and never fails the read of the links asked with it. */
export const readable = (link: string) => link.length <= LINK_MAX_LENGTH;

/** The pathname, query and fragment of a link of the stage's, which the page goes to. */
export function pathOf(href: string): string {
  const url = new URL(href);
  return `${url.pathname}${url.search}${url.hash}`;
}

/** The project's folder a link of the stage's names. */
export function folderOf(href: string): string {
  return decodeURIComponent(new URL(href).pathname.split('/')[2]!);
}

interface TextPiece {
  text: string;
  /** Set on a link of Pilot's own: the text is the link. */
  own?: true;
}

/** Plain text cut into its links of Pilot's own and the stretches between them, in order. */
export function ownLinksIn(text: string): TextPiece[] {
  const pieces: TextPiece[] = [];
  let at = 0;
  for (const match of text.matchAll(LINK_IN_TEXT)) {
    const link = trimLink(match[0]);
    if (!isOwn(link)) continue;
    if (match.index > at) pieces.push({ text: text.slice(at, match.index) });
    pieces.push({ text: link, own: true });
    at = match.index + link.length;
  }
  if (at < text.length) pieces.push({ text: text.slice(at) });
  return pieces;
}

/**
 * `text` with each link of Pilot's own in it as the full one, its thing's current link, by what its
 * links read as, in the order it holds them; one not read yet, or naming nothing, as written.
 */
export function withFullLinks(text: string, reads: readonly (Permalink | undefined)[]): string {
  let read = 0;
  return ownLinksIn(text)
    .map((piece) => (piece.own ? (reads[read++]?.thing?.link ?? piece.text) : piece.text))
    .join('');
}

/** The link a streamed text ends on, still being written: one that the next delta may go on. */
export function openLinkAtEnd(text: string): string | null {
  const last = [...text.matchAll(LINK_IN_TEXT)].at(-1);
  if (last === undefined || last.index + last[0].length !== text.length) return null;
  return trimLink(last[0]);
}

/**
 * Whether a link's words stand for the name of `thing`, the thing it names, they being none of their
 * own (F186.6): the link itself, as written, an id alone, or the thing's own path after its
 * project's folder.
 */
export function wordsAreLink(words: string, href: string, thing: Thing): boolean {
  const trimmed = words.trim();
  return trimLink(trimmed) === trimLink(href) || BARE.test(trimmed) || (ownPathOf(thing)?.test(trimmed) ?? false);
}

/** `text` as a pattern that matches it alone. */
const literally = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** An id in a path, alone or followed by a hyphen and words, which are read for nothing (F185.2). */
const slugged = (id: string | number) => `${literally(String(id))}(?:-[^/]*)?`;

/**
 * The paths after its project's folder that name `thing` in a form F185.1 lists, short or with
 * slugs, its ids deciding, an item's number in `items/` or `inbox/` alike (F185.2); none for the
 * project itself.
 */
function ownPathOf(thing: Thing): RegExp | null {
  const item = thing.item === null ? null : `(?:items|inbox)/${slugged(thing.item.seq)}`;
  let path: string;
  switch (thing.kind) {
    case 'project':
      return null;
    case 'item':
      path = item!;
      break;
    case 'block':
      // A block of no item is the draft's.
      path = `${item ?? 'project'}/blocks/${slugged(thing.block!.id)}`;
      break;
    case 'task':
      path = `plan/${slugged(thing.task!.id)}`;
      break;
    case 'note':
      path = `plan/notes/${slugged(thing.note!.id)}`;
      break;
    case 'document':
      path = ROLE_PATHS[thing.role!];
      break;
    case 'attachment':
      // Its batch and file, as its link names them.
      path = literally(decodeURIComponent(new URL(thing.link).pathname.split('/').slice(3).join('/')));
      break;
    default: {
      const unhandled: never = thing.kind;
      return unhandled;
    }
  }
  return new RegExp(`^${path}$`);
}

/**
 * `name` as a link to its thing is drawn, cut by the app at a count, never by the browser (F186.3):
 * whole within `most` characters, else its first `most`, its trailing spaces and punctuation
 * dropped, then "…".
 */
export function cutName(name: string, most: number): string {
  return name.length <= most ? name : `${name.slice(0, most).replace(NAME_END, '')}…`;
}
