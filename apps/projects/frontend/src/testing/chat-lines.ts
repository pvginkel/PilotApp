/**
 * A session as its stream gives it, invented: `claude`'s lines, the records of them, of the server's
 * own and of a person's, and the turn the view builds of them. It draws nothing, so that a test in
 * Node takes it too.
 */

import type { ClaudeLine } from '@/lib/chat/claude-lines';
import type { ChatRecord, SendRecord, ServerRecord } from '@/lib/chat/records';
import { buildChatView, type TurnView } from '@/lib/chat/view';

/** What Pilot said, a text whole. */
export const said = (words: string): ClaudeLine => ({
  type: 'assistant',
  message: { id: 'msg_text', content: [{ type: 'text', text: words }] },
  parent_tool_use_id: null,
});

/** Pilot's call `id` of the tool `name`. */
export const called = (id: string, name: string, input: Record<string, unknown>): ClaudeLine => ({
  type: 'assistant',
  message: { id: `msg_${id}`, content: [{ type: 'tool_use', id, name, input }] },
  parent_tool_use_id: null,
});

/** The result of the call `id`. */
export const answered = (id: string, content: string, isError = false): ClaudeLine => ({
  type: 'user',
  message: { role: 'user', content: [{ tool_use_id: id, type: 'tool_result', content, is_error: isError }] },
  parent_tool_use_id: null,
});

/** When a turn's first record was written: 20 October 2026 at 11:00 in Amsterdam. */
export const STARTED = '2026-10-20T09:00:00.000Z';

/** A record less its place in the session, which `recordsOf` gives it. */
type Unplaced<R> = R extends ChatRecord ? Omit<R, 'seq' | 'at'> : never;

/** A person's message, by their handle, or what the server sent a work item's turn. */
export const sent = (message: string, turn = 1, author: string | null = null): Unplaced<SendRecord> => ({ kind: 'send', turn, author, message });

/** A line of `claude`'s in a later turn than the first. */
export const lineIn = (turn: number, line: ClaudeLine): Unplaced<ChatRecord> => ({ kind: 'claude', turn, raw_offset: 0, payload: line });

/** The server's own word, in its turn unless it falls in none. */
export const server = (payload: ServerRecord['payload'], turn: number | null = 1): Unplaced<ServerRecord> => ({ kind: 'server', turn, payload });

/** The turn's end, done unless the test says how else. */
export const ended = (over: { result?: string; isError?: boolean; interrupted?: boolean } = {}, turn = 1): Unplaced<ChatRecord> => ({
  kind: 'result',
  turn,
  payload: { turn, result: null, isError: false, interrupted: false, ...over },
});

/** When a session's record `seq` was written, each a second after the one before it. */
export const atRecord = (seq: number) => new Date(Date.parse(STARTED) + (seq - 1) * 1_000).toISOString();

/** What a test builds a session of: `claude`'s lines, and records where they are not its own or fall in a later turn. */
export type Entry = ClaudeLine | Unplaced<ChatRecord>;

const isRecord = (entry: Entry): entry is Unplaced<ChatRecord> => 'kind' in entry;

/** A session's records in their order, a line of `claude`'s in the first turn unless a record of its own names another. */
export function recordsOf(...entries: Entry[]): ChatRecord[] {
  return entries.map((entry, index): ChatRecord => {
    const place = { seq: index + 1, at: atRecord(index + 1) };
    return isRecord(entry) ? { ...entry, ...place } : { kind: 'claude', turn: 1, raw_offset: index, payload: entry, ...place };
  });
}

/** The turn Pilot works in, or has done, its records `lines`, a second apart from `STARTED`, no person having sent its message. */
export function turnOf(lines: readonly ClaudeLine[], { running = true } = {}): TurnView {
  const [item] = buildChatView('chat-1', recordsOf(...lines), { running });
  if (item?.kind !== 'turn') throw new Error('A turn has a line at least');
  return item.turn;
}
