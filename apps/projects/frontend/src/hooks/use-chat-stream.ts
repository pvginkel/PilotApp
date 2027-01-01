/**
 * One Session's stream: opens it at the start, applies its frames, and after a read that failed
 * opens it again after the last record held (§3), so nothing is missed and nothing doubled.
 */

import { useEffect, useReducer, useRef } from 'react';
import { openSession } from '@/lib/chat/session-view';
import { initialStreamState, streamReducer, type ChatStreamState } from '@/lib/chat/stream-state';

const REOPEN_MS = 1500;

export function useChatStream(sessionId: string): ChatStreamState {
  const [state, dispatch] = useReducer(streamReducer, initialStreamState);
  const position = useRef(0);

  useEffect(() => {
    let retry: ReturnType<typeof setTimeout> | undefined;
    let close = () => {};
    const onLive = (live: boolean) => dispatch({ type: 'live', live });

    const open = () => {
      close = openSession(sessionId, position, {
        onFrame: (frame) => dispatch({ type: 'frame', frame, now: performance.now() }),
        onLive,
        onDrop: () => {
          onLive(false);
          retry = setTimeout(open, REOPEN_MS);
        },
      });
    };
    open();

    return () => {
      clearTimeout(retry);
      close();
    };
  }, [sessionId]);

  return state;
}
