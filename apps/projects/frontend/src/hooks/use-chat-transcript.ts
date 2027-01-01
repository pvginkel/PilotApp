/**
 * A chat of Chat's, its transcript across its runs (lib/chat/transcript.ts), from its first record:
 * each run's records applied as one Session's stream applies its own (stream-state.ts), its phantom
 * with them. Opened at the start, and after a read that failed opened again after the last record held, so
 * nothing is missed and nothing doubled. The records of a run that a read after the first gives come in as live.
 */

import { useEffect, useReducer, useRef } from 'react';
import type { ChatFrame } from '@/lib/chat/records';
import { initialStreamState, streamReducer, type ChatStreamState } from '@/lib/chat/stream-state';
import { openTranscript, type ChatRun, type Position } from '@/lib/chat/transcript';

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
  /** What is written comes as it is written, as in a Session's stream. */
  live: boolean;
}

const initial: ChatTranscript = { runs: [], streams: {}, read: false, failed: false, live: false };

type TranscriptAction =
  | { type: 'runs'; runs: ChatRun[] }
  | { type: 'frame'; run: string; frame: ChatFrame; now: number }
  | { type: 'caught-up' }
  | { type: 'live'; live: boolean }
  | { type: 'failed' };

/** Every run's stream, `act` applied to each. */
const each = (streams: ChatTranscript['streams'], act: (stream: ChatStreamState) => ChatStreamState) =>
  Object.fromEntries(Object.entries(streams).map(([run, stream]) => [run, act(stream)]));

const caughtUp = (stream: ChatStreamState) => streamReducer(stream, { type: 'frame', frame: { type: 'caught-up' }, now: 0 });

function transcriptReducer(state: ChatTranscript, action: TranscriptAction): ChatTranscript {
  switch (action.type) {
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
      return { ...state, read: true, failed: false, streams: each(state.streams, caughtUp) };
    case 'live':
      return { ...state, live: action.live, streams: each(state.streams, (stream) => streamReducer(stream, action)) };
    case 'failed':
      return { ...state, failed: true };
  }
}

const REOPEN_MS = 1500;

export function useChatTranscript(chatId: string): ChatTranscript {
  const [state, dispatch] = useReducer(transcriptReducer, initial);
  const position = useRef<Position>({ run: null, after: 0 });

  useEffect(() => {
    let retry: ReturnType<typeof setTimeout> | undefined;
    let close = () => {};
    const onLive = (live: boolean) => dispatch({ type: 'live', live });

    const open = () => {
      close = openTranscript(chatId, position, {
        onRuns: (runs) => dispatch({ type: 'runs', runs }),
        onFrame: (run, frame) => dispatch({ type: 'frame', run, frame, now: performance.now() }),
        onCaughtUp: () => dispatch({ type: 'caught-up' }),
        onLive,
        onDrop: () => {
          onLive(false);
          dispatch({ type: 'failed' });
          retry = setTimeout(open, REOPEN_MS);
        },
      });
    };
    open();

    return () => {
      clearTimeout(retry);
      close();
    };
  }, [chatId]);

  return state;
}
