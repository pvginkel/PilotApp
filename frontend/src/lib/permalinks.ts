/**
 * A link of Pilot's own in text (F185, F186): an address on this stage, under `/projects/`, which the
 * server reads back into the thing it names (POST /api/permalinks/read). A link is found in plain
 * text as the server finds one, up to a space, a bracket or a quote, the stop of the sentence it ends
 * left off; any other site's, another stage's among them, is an ordinary link (F186.6). Nothing that
 * is no link — a card, a commit, a slice number, a run's own id — is read as one (F186.7).
 */

/** A link written in text: up to a space, a bracket or a quote. */
const LINK_IN_TEXT = /https?:\/\/[^\s<>()[\]"'`]+/g;
/** The stop of the sentence a link in text ends, and the marks around it, which are no part of it. */
const SENTENCE_STOP = /[.,;:!?*_~]+$/;
/** A link's words that are an id alone, the brain's short form: `D2`, `t5`, `n64`, `271`, `items/271`. */
const BARE = /^(?:(?:items|inbox)\/)?[A-Za-z]{0,2}\d+$/;
/** What a cut name's end drops before its "…": spaces and punctuation. */
const NAME_END = /[\s.,;:!?'"“”‘’()[\]\-–—·…]+$/u;

/** A name's length in a chat message, and in an item, a document and every other text (F186.3). */
export const CHAT_NAME = 80;
export const NAME = 40;

/** A link as written in text, the stop of the sentence it ends left off. */
export const trimLink = (link: string) => link.replace(SENTENCE_STOP, '');

/**
 * Whether `href` is a link of this stage's to a project or a thing of one, its path one the page can
 * read: a link of Pilot's own. A path whose escapes do not decode names nothing and goes nowhere in
 * the page, so it is any other link.
 */
export function isOwn(href: string): boolean {
  let url: URL;
  try {
    url = new URL(href);
  } catch {
    return false;
  }
  return url.origin === window.location.origin && /^\/projects\/[^/]+/.test(url.pathname) && decodes(url.pathname);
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

/** The link a streamed text ends on, still being written: one that the next delta may go on. */
export function openLinkAtEnd(text: string): string | null {
  const last = [...text.matchAll(LINK_IN_TEXT)].at(-1);
  if (last === undefined || last.index + last[0].length !== text.length) return null;
  return trimLink(last[0]);
}

/** Whether a link's words stand for the thing's name: the link itself, as written, or an id alone (F186.6). */
export function wordsAreLink(words: string, href: string): boolean {
  const trimmed = words.trim();
  return trimLink(trimmed) === trimLink(href) || BARE.test(trimmed);
}

/**
 * `name` as a link to its thing is drawn, cut by the app at a count, never by the browser (F186.3):
 * whole within `most` characters, else its first `most`, its trailing spaces and punctuation
 * dropped, then "…".
 */
export function cutName(name: string, most: number): string {
  return name.length <= most ? name : `${name.slice(0, most).replace(NAME_END, '')}…`;
}
