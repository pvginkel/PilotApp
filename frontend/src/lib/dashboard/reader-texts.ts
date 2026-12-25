/**
 * What stands under a call in the reader (F165.4; the mockup's `reader.js`, `inputs` and `output`), from
 * its texts as the reading serves them: what came in since the call before, in time order, then what the
 * call put out. A message stands with who sent it and the images it came with; a tool's result under what
 * its call was given; Claude Code's own words where a response would stand; an interruption by itself; and
 * whatever else Claude Code added, its notices among them, together, last. A result is held on the call
 * that asked for it and stands on the one it came in with, the next, so what came in is told of two calls,
 * either of which may not have come yet. The last call has what followed it after its output.
 *
 * A transcript's text is data: a terminal's codes are left out of it here, and what Claude Code wraps a
 * command's words in; a text the server cut ends on "…". With the texts come what a call did, for its
 * line of the rail, and which of its tools failed. Pure, with no DOM.
 */

import type { Call, Reading } from './reader';
import { callWords, givenText, givenWords, toolName, type Given } from './tool-words';

/** A call's blocks, those of the calls the reading does not hold none. */
export type CallTexts = Reading['calls'][number];
type Shown = CallTexts['sent'][number];
type Block = Shown['block'];
type BlockOf<Kind extends Block['kind']> = Extract<Block, { kind: Kind }>;
type Writer = BlockOf<'user'>['writer'];
type Result = Pick<BlockOf<'tool_result'>, 'error' | 'text' | 'images'>;

/** An image that stood in the conversation: what it was, never the image. */
export type ImageShown = Result['images'][number];

/** The least a text the server cut holds, in characters (F154.7). */
const CUT = 1_500;

/** Claude Code's words for an interruption. */
const INTERRUPTED = /^\[Request interrupted by user( for tool use)?\]$/;

/** What Claude Code says of itself where a request failed for good, or a limit was met. */
const FAILED = /^API Error|hit your .*limit/i;

// ------------------------------------------------------------------ the words

const ESC = '\u001b';
const BEL = '\u0007';

/** A terminal's codes, each opening on an escape: a colour's, a style's or a cursor's; a link's or a title's; a character set's; any other; and one the text was cut in. */
const TERMINAL = new RegExp(`${ESC}(?:\\[[0-?]*[ -/]*[@-~]?|\\][^${BEL}${ESC}]*(?:${BEL}|${ESC}\\\\)?|[()][0-9A-Za-z]|[@-Z\\\\^_=>78])?`, 'g');

/** A text as it reads: a terminal's codes left out. */
export const cleaned = (text: string): string => text.replace(TERMINAL, '');

/** A message as its words: a command as it was typed, the output of one run at the prompt as it came, without the tags Claude Code keeps them in. */
export const unwrapped = (text: string): string =>
  text
    .replace(/<command-message>[\s\S]*?<\/command-message>\s*/g, '')
    .replace(/<command-name>([\s\S]*?)<\/command-name>\s*(?:<command-args>([\s\S]*?)<\/command-args>)?/g, (_, name: string, args?: string) => `${name.trim()} ${(args ?? '').trim()}`.trimEnd())
    .replace(/<((?:local-command|bash)-(?:stdout|stderr|input))>([\s\S]*?)<\/\1>/g, '$2')
    .trim();

/** The words of `text`, of a block the server cut or not. */
const wordsOf = (text: string, { length }: Shown): string => `${cleaned(text)}${length !== null && text.length >= CUT ? ' …' : ''}`;

/** A code of Claude Code's as words: "total tokens reminder". */
const codeWords = (code: string): string => code.replaceAll('_', ' ');

const capital = (words: string): string => words.charAt(0).toUpperCase() + words.slice(1);

/** Who sent a message, over it; none over a person's. */
export function senderWords(writer: Exclude<Writer, 'notice'>): string | null {
  switch (writer) {
    case 'person':
      return null;
    case 'brief':
      return 'Pilot or a script';
    case 'parent':
      return 'The agent that started it';
    case 'unknown':
      return 'Sender not recorded';
    default: {
      const other: never = writer;
      return other;
    }
  }
}

// ------------------------------------------------------------------ what came in

/** What a call drew in, `key` telling it from the others on the call for as long as it stands there. */
export type CameIn =
  /** A message, `sender` over it; `person`, who sent it in one of Pilot's chats, its words then theirs as Pilot keeps them. */
  | { kind: 'message'; key: string; at: string; sender: string | null; person: string | null; text: string; images: ImageShown[] }
  /** A tool's result, under what its call was given. */
  | { kind: 'result'; key: string; tool: string; given: string; error: boolean; text: string; images: ImageShown[] }
  | { kind: 'interrupted'; key: string; duringTool: boolean }
  /** Claude Code's own words where a response would stand. */
  | { kind: 'said'; key: string; text: string; failed: boolean }
  /** What else Claude Code added, what each is on one line. */
  | { kind: 'harness'; key: string; line: string; entries: HarnessEntry[] };

export interface HarnessEntry {
  key: string;
  title: string;
  /** Its words; none where it has none. */
  text: string | null;
  images: ImageShown[];
}

/** The most kinds a harness's line names, the rest of them counted. */
const NAMED = 3;

function listed(titles: readonly string[]): string {
  const kinds = [...new Set(titles)];
  return kinds.length <= NAMED ? kinds.join(', ') : `${kinds.slice(0, NAMED).join(', ')} and ${kinds.length - NAMED} more`;
}

const resultOf = (key: string, tool: string, given: string, { error, text, images }: Result, shown: Shown): CameIn => ({ kind: 'result', key, tool, given, error, text: wordsOf(text, shown), images });

/** The results of the tools `call` asked for, each with when it came, the earliest first. */
function resultsOf(call: CallTexts | undefined): { at: string; came: CameIn }[] {
  return (call?.sent ?? [])
    .flatMap((shown, index) => {
      const { block } = shown;
      if (block.kind !== 'tool_call' || block.result === null) return [];
      return [{ at: block.result.at, came: resultOf(`result ${index}`, toolName(block.tool), givenWords(block.tool, block.input), block.result, shown) }];
    })
    .sort((one, other) => Date.parse(one.at) - Date.parse(other.at));
}

/** The blocks `part` that came in, with the results of the tools the call `before` asked for. */
function cameIn(before: CallTexts | undefined, part: readonly Shown[]): CameIn[] {
  const results = resultsOf(before);
  const came: CameIn[] = [];
  const entries: HarnessEntry[] = [];
  // What an image stands with: the message or the entry of the line it came in.
  let holds: { images: ImageShown[] } | null = null;
  const enter = (index: number, title: string, text: string | null) => {
    const entry: HarnessEntry = { key: String(index), title, text, images: [] };
    entries.push(entry);
    holds = entry;
  };
  part.forEach((shown, index) => {
    const { block } = shown;
    while (results.length > 0 && Date.parse(results[0].at) <= Date.parse(block.at)) came.push(results.shift()!.came);
    const key = String(index);
    switch (block.kind) {
      case 'user': {
        const interrupted = INTERRUPTED.exec(block.text.trim());
        if (interrupted !== null) came.push({ kind: 'interrupted', key, duringTool: interrupted[1] !== undefined });
        else if (block.writer === 'notice') enter(index, 'notice', wordsOf(block.text, shown));
        else {
          const text = wordsOf(block.text, shown);
          const message = { kind: 'message' as const, key, at: block.at, sender: senderWords(block.writer), person: block.person, text: block.person === null ? unwrapped(text) : text, images: [] };
          came.push(message);
          holds = message;
        }
        break;
      }
      case 'image':
        holds?.images.push({ media_type: block.media_type, size: block.size });
        break;
      case 'tool_result':
        came.push(resultOf(key, 'Tool', '', block, shown));
        break;
      case 'synthetic':
        came.push({ kind: 'said', key, text: wordsOf(block.text, shown).trim(), failed: FAILED.test(block.text) });
        break;
      case 'attachment':
        enter(index, codeWords(block.type), wordsOf(block.text, shown));
        break;
      case 'system':
        enter(index, block.subtype === null ? 'system line' : codeWords(block.subtype), block.text === null ? null : wordsOf(block.text, shown));
        break;
      default:
        throw new Error(`A block of the kind ${block.kind} came in`);
    }
  });
  came.push(...results.map((result) => result.came));
  if (entries.length > 0) came.push({ kind: 'harness', key: 'harness', line: listed(entries.map(({ title }) => title)), entries: entries.map((entry) => ({ ...entry, title: capital(entry.title) })) });
  return came;
}

/** What came in with the call `own`, the one `before` it holding its tools' results. */
export const received = (before: CallTexts | undefined, own: CallTexts | undefined): CameIn[] => cameIn(before, own?.received ?? []);

/** What followed the last call, its own tools' results first. */
export const followed = (last: CallTexts): CameIn[] => cameIn(last, last.after);

// ------------------------------------------------------------------ what it put out

export type PutOut =
  /** Its words, Markdown. */
  | { kind: 'text'; key: string; text: string }
  /** Its thinking; no text where the file has none. */
  | { kind: 'thinking'; key: string; text: string | null }
  /** A tool it called; `conversation`, that of the sub-agent it started. */
  | { kind: 'tool'; key: string; tool: string; given: string; whole: string; conversation: string | null };

/** What the call put out, in order; thinking the file has no text of told only where the call did nothing else. */
export function putOut({ sent }: CallTexts): PutOut[] {
  const out = sent.map((shown, index): PutOut => {
    const { block } = shown;
    const key = String(index);
    switch (block.kind) {
      case 'text':
        return { kind: 'text', key, text: wordsOf(block.text, shown) };
      case 'thinking':
        return { kind: 'thinking', key, text: block.text.trim() === '' ? null : wordsOf(block.text, shown) };
      case 'tool_call':
        return { kind: 'tool', key, tool: toolName(block.tool), given: givenWords(block.tool, block.input), whole: wordsOf(givenText(block.input), shown), conversation: block.conversation };
      default:
        throw new Error(`A call put out a block of the kind ${block.kind}`);
    }
  });
  const told = out.filter((each) => each.kind !== 'thinking' || each.text !== null);
  return told.length > 0 ? told : out.slice(0, 1);
}

// ------------------------------------------------------------------ the rail

/** The most of what a call did that a line of the rail holds, and its tooltip. */
const LINE = 120;
const TOOLTIP = 300;

/** The first words of a text in Markdown, its signs left out. */
const plain = (text: string): string =>
  text
    .replace(/```[\s\S]*?(?:```|$)/g, ' ')
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/^\s*(?:#+|>+|[-*+])\s/gm, ' ')
    .replace(/[*`|]+/g, '')
    .replace(/\s+/g, ' ')
    .trim();

/** What a call did, for its line of the rail, and more of it for its tooltip: its tools, each with what it was given; else its first words; else that it thought. None where it put out nothing, or its texts have not come. */
export function didWords(texts: CallTexts | undefined): { line: string; title: string } | null {
  const blocks = (texts?.sent ?? []).map(({ block }) => block);
  const tools = blocks.flatMap((block) => (block.kind === 'tool_call' ? [cleaned(callWords(block.tool, block.input as Given))] : []));
  if (tools.length > 0) return { line: tools.join('; ').slice(0, LINE), title: tools.join('\n').slice(0, TOOLTIP) };
  const words = blocks.flatMap((block) => (block.kind === 'text' ? [plain(cleaned(block.text))] : [])).find((text) => text !== '');
  if (words !== undefined) return { line: words.slice(0, LINE), title: words.slice(0, TOOLTIP) };
  return blocks.length === 0 ? null : { line: 'Thought', title: 'Thinking alone' };
}

/** The tools of the call that failed, each by its name, as often as it did; not a use that was denied, which an event of the call says. */
export function failedTools(texts: CallTexts | undefined, { events }: Pick<Call, 'events'>): string[] {
  const denied = events.flatMap(({ kind, detail }) => (kind === 'denied' && detail.tool !== null ? [detail.tool] : []));
  return (texts?.sent ?? []).flatMap(({ block }) => {
    if (block.kind !== 'tool_call' || !block.result?.error) return [];
    const at = denied.indexOf(block.tool);
    if (at >= 0) denied.splice(at, 1);
    return at < 0 ? [toolName(block.tool)] : [];
  });
}
