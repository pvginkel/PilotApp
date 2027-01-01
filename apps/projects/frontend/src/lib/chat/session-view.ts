/**
 * A view of one Session's records on PilotApp's API (docs/sessions.md, "The stream"): what is written after a record number,
 * read by page, and then live, each frame on the Session's channel (`live-view.ts`). With no stream it reads the records there
 * are, and nothing comes live.
 */

import { api } from '@/lib/api/generated/client';
import { follow } from '@/lib/channels';
import { LiveView, type LastRead } from './live-view';
import type { ChatFrame, ChatRecord } from './records';

interface SessionHandlers {
  onFrame: (frame: ChatFrame) => void;
  /** Whether what is written comes as it is written from here on. */
  onLive: (live: boolean) => void;
  /** The view dropped: the client opens it again after the last record it holds. */
  onDrop: () => void;
}

/** The most records a page of the read holds. */
const PAGE = 200;

/** Opens the view after the record `position`, 0 for all of them, which moves with every record given; what it returns closes it. */
export function openSession(sessionId: string, position: { current: number }, { onFrame, onLive, onDrop }: SessionHandlers): () => void {
  const give = (frame: ChatFrame) => {
    if (frame.type === 'record') position.current = Math.max(position.current, frame.record.seq);
    onFrame(frame);
  };

  const read = async (): Promise<LastRead | null> => {
    for (;;) {
      const { data, error } = await api.GET('/api/projects/ui/sessions/{session_id}/records', {
        params: { path: { session_id: sessionId }, query: { after: position.current, limit: PAGE } },
      });
      if (view.isClosed()) return null;
      if (data === undefined) throw new Error(`The session's records did not load: ${JSON.stringify(error)}`);
      const records = data.records as ChatRecord[];
      for (const record of records) give({ type: 'record', record });
      if (records.length < PAGE) {
        give({ type: 'caught-up' });
        if (data.ended) give({ type: 'end' });
        return new Map([[sessionId, position.current]]);
      }
    }
  };

  const view = new LiveView({ follow, read, give: (_run, frame) => give(frame), onLive, onDrop });
  view.hearRun(sessionId);
  view.readOn();
  return () => view.close();
}
