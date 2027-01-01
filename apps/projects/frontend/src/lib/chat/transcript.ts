/**
 * A view of a chat of Chat's, its transcript across its runs, on PilotApp's API (docs/standalone-chats.md,
 * "The transcript and live frames"): its records after a position, a run and a record number in it, read by page across its
 * runs in order, each page with every run of the chat, and then live, each run's frames on the channel of its own Session
 * (`live-view.ts`).
 *
 * It hears every run that a read gives as open. A run that begins later is named by the chat's own event, as it is made or as
 * its first turn begins, and is heard from then on, so that its first words come as they are written. The chat's new runs and
 * their ends have the view read on. A frame of a run that no read has given yet is dropped, since the read that gives the run
 * has its records. With no stream the view reads, and nothing comes live.
 */

import { api } from '@/lib/api/generated/client';
import type { components } from '@/lib/api/generated/types';
import { CHATS } from '@/lib/channel-names';
import { follow } from '@/lib/channels';
import { LiveView, type LastRead } from './live-view';
import type { ChatFrame, ChatRecord } from './records';

export type ChatRun = components['schemas']['StandaloneChatRecordPageSchema.10cbd67.StandaloneChatRunSchema'];

/** Where the records held end: the run of the last, and its number in that run; none held, no run. */
export interface Position {
  run: string | null;
  after: number;
}

/** What `standalone_chat_changed` carries: the chat, what moved of it, and the run that this is about, none for a move of the chat itself. */
export interface ChatChanged {
  chat_id: string;
  change: string;
  run_id: string | null;
}

/** What of a chat moving its view reads on for: its runs and their records. */
const READ_ON = new Set(['made', 'turn_began', 'turn_ended', 'closed']);

interface TranscriptHandlers {
  /** Every run of the chat, in order, as a read gave them. */
  onRuns: (runs: ChatRun[]) => void;
  /** A frame of a run. */
  onFrame: (run: string, frame: ChatFrame) => void;
  /** A read has given every record written before it began. */
  onCaughtUp: () => void;
  /** Whether what is written comes as it is written from here on. */
  onLive: (live: boolean) => void;
  /** A read failed, and the view dropped: the client opens it again from the position it holds. */
  onDrop: () => void;
}

/** The most records a page of the read holds. */
const PAGE = 200;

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

/** Opens the chat's transcript from `position` on, which moves with every record given; what it returns closes it. */
export function openTranscript(chatId: string, position: { current: Position }, { onRuns, onFrame, onCaughtUp, onLive, onDrop }: TranscriptHandlers): () => void {
  /** The runs the reads gave, in order. */
  let order: string[] = [];

  const give = (run: string, frame: ChatFrame) => {
    if (!order.includes(run)) return;
    if (frame.type === 'record') position.current = advanced(position.current, order, run, frame.record.seq);
    onFrame(run, frame);
  };

  const takeRuns = (runs: ChatRun[]) => {
    order = runs.map((each) => each.id);
    onRuns(runs);
    for (const run of runs) if (run.closed_at === null) view.hearRun(run.id);
  };

  const read = async (): Promise<LastRead | null> => {
    const lastRead = new Map<string, number>();
    for (;;) {
      const { run, after } = position.current;
      const { data } = await api.GET('/api/projects/ui/chat/{chat_id}/records', {
        params: { path: { chat_id: chatId }, query: { run: run ?? undefined, after, limit: PAGE } },
      });
      if (view.isClosed()) return null;
      if (data === undefined) throw new Error(`The chat's records did not load: ${chatId}`);
      takeRuns(data.runs);
      for (const { run: of, record } of data.records) {
        give(of, { type: 'record', record: record as ChatRecord });
        lastRead.set(of, record.seq);
      }
      if (!data.more) {
        onCaughtUp();
        return lastRead;
      }
    }
  };

  const view = new LiveView({ follow, read, give, onLive, onDrop });
  view.hear(CHATS, {
    standalone_chat_changed: (data) => {
      const { chat_id, change, run_id } = data as ChatChanged;
      if (chat_id !== chatId || !READ_ON.has(change)) return;
      if (run_id !== null) view.hearRun(run_id);
      view.readOn();
    },
  });
  view.readOn();
  return () => view.close();
}
