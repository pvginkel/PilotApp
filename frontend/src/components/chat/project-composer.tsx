/**
 * The Chat tab's composer, the shared one (composer.tsx) with the project chat's own over it. Pilot
 * answers in it, and Stop shows in every member's composer whoever sent the message. A message with
 * no chat open starts one, which the tab shows where it opens. Its words are kept by the project,
 * under `chat/<project id>` (use-discuss.ts). What Discuss quoted stands over the field as a chip,
 * with its remove, kept in the browser beside the words until the server takes its message, and
 * goes out as its tag before the words (F38.3, F39.3); Discuss puts the focus in the field, once
 * nothing lies over it. In an archived project it takes no message, and says why (F128.5); the
 * server refuses one all the same. In a draft it lies over the definition chat, in the timeline's
 * column (F46.1), and so does a new project's, whose box its first send wires (`new-project.tsx`),
 * its field waiting from that send until the draft shows.
 */

import { useEffect, useRef } from 'react';
import { useSendMessage, useStopChat } from '@/hooks/use-chats';
import { composerField, focusTaken, useDiscussed } from '@/hooks/use-discuss';
import { useArchived } from '@/hooks/use-projects';
import { useSendOnWay } from '@/hooks/use-stand-ins';
import type { ChatHome } from './chat-empty-state';
import { Composer } from './composer';
import { PILOT } from './party';
import { ComposerQuote } from './quote-chip';

interface ProjectComposerProps {
  projectId: string;
  /** Where the chat it sends to stands. */
  home: ChatHome;
  /** Whether Pilot answers in the project's chat. */
  answering: boolean;
  /** A message of this browser's left for the server. */
  onSent: () => void;
  /** Discuss put the focus in the field. */
  onDiscussed: () => void;
  /** It lies under a tab or the overlay: it takes no focus. */
  covered: boolean;
}

export function ProjectComposer({ projectId, home, answering, onSent, onDiscussed, covered }: ProjectComposerProps) {
  const chatKey = composerField(projectId);
  const discussed = useDiscussed(projectId);
  const { focus, drop } = discussed;
  const sending = useSendMessage(projectId);
  const stopping = useStopChat(projectId);
  const archived = useArchived(projectId);
  const onWay = useSendOnWay(chatKey);
  const field = useRef<HTMLTextAreaElement>(null);
  // The quote of the message on its way stands with it.
  const quote = discussed.quote === onWay?.quote ? null : discussed.quote;

  useEffect(() => {
    if (!focus || covered) return;
    focusTaken(projectId);
    field.current!.focus();
    onDiscussed();
  }, [focus, covered, projectId, onDiscussed]);

  const leaveOut = () => {
    drop(quote!);
    field.current!.focus();
  };

  return (
    <Composer
      chatKey={chatKey}
      home={home}
      party={PILOT}
      answering={answering}
      send={sending.act}
      stop={stopping}
      onSent={onSent}
      onTaken={quote === null ? undefined : () => drop(quote)}
      field={field}
      quote={quote}
      disabled={archived}
    >
      {archived && (
        <p className="mb-2 text-sm/[1.6] text-muted-foreground" data-testid="chat.composer.archived">
          The project is archived: bring it back to message Pilot.
        </p>
      )}
      {quote !== null && <ComposerQuote quote={quote} onRemove={leaveOut} />}
    </Composer>
  );
}
