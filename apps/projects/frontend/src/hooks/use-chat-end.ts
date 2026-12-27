/**
 * A chat of Chat's at its end (chat-conversation.tsx): its transcript pinned there
 * (use-sticky-bottom.ts), and whether the chat shows there now, `atEnd`, by its two reads, its own
 * and its transcript's: both landed, the latest of neither failed, the column pinned, and no view
 * over the chat. While it does, the chat is seen (use-chat-acts.ts).
 */

import { useRef } from 'react';
import type { ChatTranscript } from '@/hooks/use-chat-transcript';
import type { OpenChat } from '@/hooks/use-open-chat';
import { useStickyBottom } from '@/hooks/use-sticky-bottom';

/** A chat's two reads, its own and its transcript's. */
export interface ChatReads {
  /** The chat, undefined until it is read. */
  chat: OpenChat | undefined;
  /** The latest read of the chat failed. */
  failed: boolean;
  transcript: ChatTranscript;
}

/** The refs are the column's; `covered` is whether a view lies over the chat. */
export function useChatEnd({ chat, failed, transcript }: ChatReads, covered: boolean) {
  const container = useRef<HTMLDivElement>(null);
  const wrapper = useRef<HTMLDivElement>(null);
  const { stick, stuck } = useStickyBottom(container, wrapper, 'chats.chat');
  const shown = chat !== undefined && transcript.read && !failed && !transcript.failed;
  return { container, wrapper, stick, atEnd: shown && stuck && !covered };
}
