/**
 * A chat of Chat's, its transcript across its runs, on PilotApp's API (docs/standalone-chats.md,
 * "The transcript and live frames"): one view of its live frames on the browser's SSE connection,
 * each run's travelling as a Session's frames do, the SSE event `session` naming the run; and its
 * records after a position, a run and a record number in it, read by page across its runs in
 * order, each page with every run of the chat.
 *
 * As a Session's stream does (transport.ts), it subscribes its view first, then reads: the live
 * frames that come during a read wait for its end, a partial among them that came before a record
 * the read gave of its run is stale and dropped, and a record got both ways is the same run and
 * `seq`, which the client's reducer drops. A frame of a run no read has given is another view's,
 * or a new run's, whose records the next read gives: it is dropped. The view reads again from the
 * position it holds when asked (`again()`), as the chat's new runs and their ends ask; one asked
 * during a read follows it. With no connection it reads and nothing comes live. A subscribe that
 * fails, a refused one included, or a read that fails drops the view, which the client reopens.
 */

import type { SseContextValue } from '@/contexts/sse-context-base';
import { api } from '@/lib/api/generated/client';
import type { components } from '@/lib/api/generated/types';
import { makeUniqueToken } from '@/lib/utils/random';
import type { ChatFrame, ChatRecord } from './records';
import { SESSION_EVENT, fresh, frameOf, type SessionEvent } from './transport';

export type ChatRun = components['schemas']['StandaloneChatRecordPageSchema.10cbd67.StandaloneChatRunSchema'];

/** Where the records held end: the run of the last, and its number in that run; none held, no run. */
export interface Position {
  run: string | null;
  after: number;
}

interface TranscriptHandlers {
  /** Every run of the chat, in order, as a read gave them. */
  onRuns: (runs: ChatRun[]) => void;
  /** A frame of a run a read gave. */
  onFrame: (run: string, frame: ChatFrame) => void;
  /** A read has given every record written before it began: what comes after it is live. */
  onCaughtUp: () => void;
  /** The view dropped, `failed` where a read of the records failed: the client reopens it from the position it holds. */
  onDrop: (failed: boolean) => void;
}

export interface TranscriptView {
  close: () => void;
  /** Reads the records after the position again, with the runs: a new run's among them. */
  again: () => void;
}

/** The most records a page of the read holds. */
const PAGE = 200;

/** A read of the records that failed, as against a refused subscribe. */
class ReadFailed extends Error {}

/** A live frame and the run it is of. */
interface RunFrame {
  run: string;
  frame: ChatFrame;
}

/**
 * The position once `run`'s record `seq` is given, the runs in `order`: on in the run it holds, or
 * at a later run's record; as it was for an earlier run's.
 */
function advanced(position: Position, order: string[], run: string, seq: number): Position {
  const { run: at, after } = position;
  if (run === at) return { run, after: Math.max(after, seq) };
  if (at === null || order.indexOf(run) > order.indexOf(at)) return { run, after: seq };
  return position;
}

/** Subscribes the view to the chat's live frames: it throws where the stream refuses the view. */
async function subscribe(path: { chat_id: string }, view: { request_id: string; view: string }): Promise<void> {
  const { response } = await api.POST('/api/standalone-chats/{chat_id}/stream', { params: { path }, body: view });
  if (!response.ok) throw new Error(`The chat's stream refused the view: ${response.status}`);
}

/**
 * Reads the chat's records after the position by page, each page's runs to `onRuns` before its
 * records go to `give`: the last number read of each run, or null where the view closed meanwhile.
 */
async function readRecords(
  chatId: string,
  position: { current: Position },
  onRuns: (runs: ChatRun[]) => void,
  give: (run: string, frame: ChatFrame) => void,
  closed: () => boolean,
): Promise<Map<string, number> | null> {
  const path = { chat_id: chatId };
  const lastRead = new Map<string, number>();
  for (;;) {
    const { run, after } = position.current;
    const { data } = await api.GET('/api/standalone-chats/{chat_id}/records', {
      params: { path, query: { run: run ?? undefined, after, limit: PAGE } },
    });
    if (closed()) return null;
    if (data === undefined) throw new ReadFailed(`The chat's records did not load: ${chatId}`);
    onRuns(data.runs);
    for (const { run: of, record } of data.records) {
      give(of, { type: 'record', record: record as ChatRecord });
      lastRead.set(of, record.seq);
    }
    if (!data.more) return lastRead;
  }
}

/**
 * The live frames that came during a read, run by run in `order`, each run's less the partials that
 * came before a record the read gave of it (`lastRead`).
 */
function freshByRun(came: RunFrame[], order: string[], lastRead: Map<string, number>): RunFrame[] {
  return order.flatMap((run) => {
    const frames = came.filter((each) => each.run === run).map((each) => each.frame);
    return fresh(frames, lastRead.get(run) ?? 0).map((frame) => ({ run, frame }));
  });
}

/**
 * The chat's transcript from `position` on, its records and then what is written live, on the
 * browser's SSE connection `requestId`, none while it is down. `position` moves with every record
 * given, so that a view opened again reads on from it.
 */
export function openTranscript(
  requestId: string | null,
  addEventListener: SseContextValue['addEventListener'],
  chatId: string,
  position: { current: Position },
  { onRuns, onFrame, onCaughtUp, onDrop }: TranscriptHandlers,
): TranscriptView {
  const path = { chat_id: chatId };
  const view = { request_id: requestId ?? '', view: makeUniqueToken(16) };
  let closed = false;
  let subscribed = false;
  /** The runs the reads gave, in order. */
  let order: string[] = [];
  /** The live frames that came during a read, by their run; null while none is under way. */
  let waiting: RunFrame[] | null = [];
  /** A read is under way, or the first one waits on the subscribe. */
  let reading = true;
  let readAgain = false;

  const give = (run: string, frame: ChatFrame) => {
    if (frame.type === 'record') position.current = advanced(position.current, order, run, frame.record.seq);
    onFrame(run, frame);
  };

  const unlisten =
    requestId === null
      ? () => {}
      : addEventListener(SESSION_EVENT, (data) => {
          const event = data as SessionEvent;
          if (closed) return;
          const frame = frameOf(event);
          if (waiting !== null) waiting.push({ run: event.session, frame });
          else if (order.includes(event.session)) give(event.session, frame);
        });

  // A view the DELETE misses goes with its connection.
  const unsubscribe = () => void api.DELETE('/api/standalone-chats/{chat_id}/stream', { params: { path }, body: view }).catch(() => {});
  const close = () => {
    closed = true;
    unlisten();
    if (subscribed) unsubscribe();
  };

  const takeRuns = (runs: ChatRun[]) => {
    order = runs.map((each) => each.id);
    onRuns(runs);
  };

  const read = async () => {
    reading = true;
    waiting ??= [];
    const lastRead = await readRecords(chatId, position, takeRuns, give, () => closed);
    if (lastRead === null) return;
    onCaughtUp();
    const came = waiting;
    waiting = null;
    for (const { run, frame } of freshByRun(came, order, lastRead)) give(run, frame);
    reading = false;
    if (readAgain) {
      readAgain = false;
      await read();
    }
  };

  const fail = (error: unknown) => {
    if (closed) return;
    close();
    onDrop(error instanceof ReadFailed);
  };

  const run = async () => {
    if (requestId !== null) {
      await subscribe(path, view);
      if (closed) {
        unsubscribe();
        return;
      }
      subscribed = true;
    }
    await read();
  };

  run().catch(fail);
  return {
    close,
    again: () => {
      if (closed) return;
      if (reading) readAgain = true;
      else read().catch(fail);
    },
  };
}
