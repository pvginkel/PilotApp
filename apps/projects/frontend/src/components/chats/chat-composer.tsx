/**
 * The composer of a chat of Chat's that exists (F178.6): the shared one (composer.tsx), its party
 * the chat's, its foot's right the chat's own model and effort, fixed at its first Send ("Chosen at
 * the start"), with no `…` menu. Its message goes to the chat whoever started it, a stopped chat's
 * resuming it (F180.3). While its party answers Stop stands in Send's place in every viewer's
 * composer, whoever sent the message (F182.11); the field takes typing meanwhile, and nothing is
 * sent until the answer ends. Its words are kept by the chat (use-chat-acts.ts). Drawn for the chat
 * a new chat's first Send made, it takes the focus from that field. On a chat whose environment is
 * gone the bar stands over it and the box is disabled whole, Send's tooltip "Pick an environment
 * first" (F180.5; gone-environment.tsx); it takes the focus once a pick of this page's binds it.
 */

import { useEffect, useRef, type RefObject } from 'react';
import { focusField } from '@/components/chat/chat-field';
import { Composer, NOWHERE } from '@/components/chat/composer';
import { CLAUDE, PILOT } from '@/components/chat/party';
import { GoneBar } from '@/components/chats/gone-environment';
import { chatComposerKey, focusAsked, useChatSend, useChatStop } from '@/hooks/use-chat-acts';
import { goneEnvironment, type OpenChat } from '@/hooks/use-open-chat';

interface ChatComposerProps {
  chat: OpenChat;
  /** A message of this browser's left for the server. */
  onSent: () => void;
  /** The picker the gone environment's bar opens stands. */
  picking: boolean;
  /** The gone environment's bar's press. */
  onPick: () => void;
  /** The gone environment's bar's button. */
  pickButton: RefObject<HTMLButtonElement | null>;
}

export function ChatComposer({ chat, onSent, picking, onPick, pickButton }: ChatComposerProps) {
  const sending = useChatSend(chat.id);
  const stopping = useChatStop(chat.id);
  const field = useRef<HTMLDivElement>(null);
  const gone = goneEnvironment(chat);
  const nowhere = gone !== null;
  useEffect(() => {
    if (!nowhere && focusAsked(chat.id)) focusField(field.current!);
  }, [chat.id, nowhere]);
  return (
    <Composer
      chatKey={chatComposerKey(chat.id)}
      home="feed"
      party={chat.kind === 'pilot' ? PILOT : CLAUDE}
      runsOn={{ model: chat.model, reasoning_effort: chat.reasoning_effort }}
      answering={chat.answering}
      send={sending.act}
      stop={stopping}
      onSent={onSent}
      field={field}
      enter="chat"
      off={nowhere ? NOWHERE : undefined}
    >
      {gone !== null && <GoneBar environment={gone} picking={picking} onPick={onPick} button={pickButton} />}
    </Composer>
  );
}
