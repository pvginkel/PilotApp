/**
 * A chat as its session's stream gives it, invented: `claude`'s lines, the turn the view builds of
 * them, and the column they stand in, pinned to its end as a project's chat is (project-chat.tsx).
 */

import { useRef, useState, type ReactNode } from 'react';
import type { ChatHome } from '@/components/chat/chat-empty-state';
import { ChatColumn } from '@/components/chat/chat-column';
import { ComposerBox } from '@/components/chat/composer';
import { PILOT } from '@/components/chat/party';
import { useStickyBottom } from '@/hooks/use-sticky-bottom';
import type { ClaudeLine } from '@/lib/chat/claude-lines';
import type { ChatRecord } from '@/lib/chat/records';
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

/** The turn Pilot works in, or has done, its records `lines`, a second apart from `STARTED`, no person having sent its message. */
export function turnOf(lines: readonly ClaudeLine[], { running = true } = {}): TurnView {
  const at = (index: number) => new Date(Date.parse(STARTED) + index * 1_000).toISOString();
  const records = lines.map((payload, index): ChatRecord => ({ kind: 'claude', seq: index + 1, turn: 1, at: at(index), raw_offset: index, payload }));
  const [item] = buildChatView('chat-1', records, { running });
  if (item?.kind !== 'turn') throw new Error('A turn has a line at least');
  return item.turn;
}

/** The composer's box of a chat with Pilot, its field holding what is typed. */
export function Box({ home = 'panel', ...props }: { home?: ChatHome } & Partial<Parameters<typeof ComposerBox>[0]>) {
  const field = useRef<HTMLDivElement>(null);
  const [text, setText] = useState('');
  return (
    <ComposerBox
      home={home}
      party={PILOT}
      runsOn={{ model: 'opus', reasoning_effort: 'xhigh' }}
      field={field}
      text={text}
      onChange={setText}
      onSend={() => {}}
      sendable={text.trim() !== ''}
      {...props}
    />
  );
}

/**
 * A chat's column down the window, `width` wide, the side panel's by default: its transcript, which
 * is pinned to its end as a chat's is, over its composer. `data-stuck` says whether it pins now.
 */
export function Transcript({ home = 'panel', width = 420, children }: { home?: ChatHome; width?: number | string; children: ReactNode }) {
  const container = useRef<HTMLDivElement>(null);
  const wrapper = useRef<HTMLDivElement>(null);
  const { stuck } = useStickyBottom(container, wrapper, 'chat');
  return (
    <div className="h-window flex flex-col" style={{ width }} data-stuck={stuck} data-testid="transcript">
      <ChatColumn home={home} covered={false} container={container} wrapper={wrapper} composer={<Box home={home} />} testId="panel.chat">
        {children}
      </ChatColumn>
    </div>
  );
}
