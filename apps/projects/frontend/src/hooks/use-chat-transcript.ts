/**
 * A chat of Chat's, its transcript across its runs (lib/chat/transcript.ts), from its first record:
 * each run's records applied as one Session's stream applies its own (stream-state.ts), its phantom
 * with them. Opened at the start, and after a drop opened again after the last record held, so
 * nothing is missed and nothing doubled; a new connection opens it the same way. It reads again as
 * the chat's runs move (`standalone_chat_changed`: made, a turn begun or ended, a run closed), the
 * records of a run that a read after the first gives coming in as live.
 */

import { useEffect, useReducer, useRef } from 'react';
import { useSseContext } from '@/contexts/sse-context';
import type { ChatFrame } from '@/lib/chat/records';
import { initialStreamState, streamReducer, type ChatStreamState } from '@/lib/chat/stream-state';
import { openTranscript, type ChatRun, type Position, type TranscriptView } from '@/lib/chat/transcript';

export type { ChatRun };

export interface ChatTranscript {
  /** The chat's runs, in order, as the latest read gave them. */
  runs: ChatRun[];
  /** Each run's stream, by the run's id. */
  streams: Readonly<Record<string, ChatStreamState>>;
  /** Its first read has landed. */
  read: boolean;
  /** Its latest read failed. */
  failed: boolean;
  status: 'connecting' | 'open' | 'dropped';
}

const initial: ChatTranscript = { runs: [], streams: {}, read: false, failed: false, status: 'connecting' };

type TranscriptAction =
  | { type: 'connecting' }
  | { type: 'runs'; runs: ChatRun[] }
  | { type: 'frame'; run: string; frame: ChatFrame; now: number }
  | { type: 'caught-up' }
  | { type: 'dropped'; failed: boolean };

/** Every run's stream, `act` applied to each. */
const each = (streams: ChatTranscript['streams'], act: (stream: ChatStreamState) => ChatStreamState) =>
  Object.fromEntries(Object.entries(streams).map(([run, stream]) => [run, act(stream)]));

const caughtUp = (stream: ChatStreamState) => streamReducer(stream, { type: 'frame', frame: { type: 'caught-up' }, now: 0 });

function transcriptReducer(state: ChatTranscript, action: TranscriptAction): ChatTranscript {
  switch (action.type) {
    case 'connecting':
      return { ...state, status: 'connecting', streams: each(state.streams, (stream) => streamReducer(stream, { type: 'connecting' })) };
    case 'runs': {
      const added = action.runs.filter((run) => !(run.id in state.streams));
      if (added.length === 0) return { ...state, runs: action.runs };
      // A run read after the first read came live.
      const fresh = state.read ? caughtUp(initialStreamState) : initialStreamState;
      return { ...state, runs: action.runs, streams: { ...state.streams, ...Object.fromEntries(added.map((run) => [run.id, fresh])) } };
    }
    case 'frame': {
      const stream = state.streams[action.run];
      if (stream === undefined) return state;
      return { ...state, streams: { ...state.streams, [action.run]: streamReducer(stream, { type: 'frame', frame: action.frame, now: action.now }) } };
    }
    case 'caught-up':
      return { ...state, read: true, failed: false, status: 'open', streams: each(state.streams, caughtUp) };
    case 'dropped':
      return {
        ...state,
        status: 'dropped',
        failed: state.failed || action.failed,
        streams: each(state.streams, (stream) => streamReducer(stream, { type: 'dropped' })),
      };
  }
}

const RECONNECT_MS = 1500;

/** What of a chat moving its view reads again for: its runs and their records. */
const READ_AGAIN = new Set(['made', 'turn_began', 'turn_ended', 'closed']);

interface ChatChanged {
  chat_id: string;
  change: string;
}

export function useChatTranscript(chatId: string): ChatTranscript {
  const { isConnected, requestId, addEventListener } = useSseContext();
  const connection = isConnected ? requestId : null;
  const [state, dispatch] = useReducer(transcriptReducer, initial);
  const position = useRef<Position>({ run: null, after: 0 });
  const view = useRef<TranscriptView | null>(null);

  useEffect(() => {
    let disposed = false;
    let retry: ReturnType<typeof setTimeout> | undefined;

    const connect = () => {
      dispatch({ type: 'connecting' });
      view.current = openTranscript(connection, addEventListener, chatId, position, {
        onRuns: (runs) => dispatch({ type: 'runs', runs }),
        onFrame: (run, frame) => dispatch({ type: 'frame', run, frame, now: performance.now() }),
        onCaughtUp: () => dispatch({ type: 'caught-up' }),
        onDrop: (failed) => {
          dispatch({ type: 'dropped', failed });
          if (!disposed) retry = setTimeout(connect, RECONNECT_MS);
        },
      });
    };
    connect();

    return () => {
      disposed = true;
      clearTimeout(retry);
      view.current?.close();
    };
  }, [connection, addEventListener, chatId]);

  useEffect(
    () =>
      addEventListener('standalone_chat_changed', (data) => {
        const { chat_id: changed, change } = data as ChatChanged;
        if (changed === chatId && READ_AGAIN.has(change)) view.current?.again();
      }),
    [addEventListener, chatId],
  );

  return state;
}
