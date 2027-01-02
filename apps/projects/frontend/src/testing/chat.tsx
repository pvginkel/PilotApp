/**
 * A chat's column, pinned to its end as a project's chat is (project-chat.tsx), and the lines that
 * stand in it (chat-lines.ts).
 */

import { useRef, useState, type ReactNode } from 'react';
import type { ChatHome } from '@/components/chat/chat-empty-state';
import { ChatColumn } from '@/components/chat/chat-column';
import { ComposerBox } from '@/components/chat/composer';
import { PILOT } from '@/components/chat/party';
import { useStickyBottom } from '@/hooks/use-sticky-bottom';

export { answered, called, said, STARTED, turnOf } from '@/testing/chat-lines';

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
      enter="project"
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
