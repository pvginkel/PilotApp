/**
 * A conversation's transcript in the overlay (F150.24), at its own address, by its id, where a work
 * item's session log opens (F69.1): off a phone the session log's popover over the tab showing, on
 * a phone a view pushed over the tabs (F98.4). Its head is "Conversation" under the conversation's
 * icon, the conversation's id its tooltip, over the caller's environment in a work item's env chip
 * (environment-chip.tsx), the session where the call named one, and "Open" or "Closed"; while Pilot answers it
 * carries Stop, a chat's, any person's and taken at once with no question first (F44). It never
 * carries Discuss. Its body is the transcript as a chat's (`ChatSection`), streamed from the first
 * record while it is open: the caller's messages on the right under the environment's name,
 * Pilot's replies with their steps, the working cue and the phantom, ending on "Conversation closed
 * · <time>"; it sticks to the end while it grows, and only the reader's own scrolling lets go. It
 * follows the conversation as the timeline reads it, live. An address that names no conversation
 * of the project reads "The conversation did not load".
 */

import { useMemo, useRef, type ReactNode, type RefObject } from 'react';
import { Square } from 'lucide-react';
import { ChatSection } from '@/components/chat/chat-section';
import { PILOT } from '@/components/chat/party';
import type { ChatPeople } from '@/components/chat/people';
import { DidNotLoad, Overlay } from '@/components/overlay/overlay';
import { EnvironmentChip } from '@/components/shared/environment-chip';
import { CONVERSATION } from '@/components/timeline/kinds';
import { useConversationStop, useStopConversation } from '@/hooks/use-conversations';
import { useOverlayClose } from '@/hooks/use-overlay-close';
import { useStickyBottom } from '@/hooks/use-sticky-bottom';
import { useGetProjectsTimelineByProjectId } from '@/lib/api/generated/hooks';
import type { components } from '@/lib/api/generated/types';

type Conversation = components['schemas']['TimelineSchema.1fdd8ae.TimelineConversationSchema'];

const { icon: Icon, label } = CONVERSATION;

interface ConversationOverlayProps {
  projectId: string;
  conversationId: string;
}

export function ConversationOverlay({ projectId, conversationId }: ConversationOverlayProps) {
  const { data, error } = useGetProjectsTimelineByProjectId({ path: { project_id: projectId } });
  const conversation = data?.conversations.find((each) => each.id === conversationId);
  const failed = error !== null || (data !== undefined && conversation === undefined);
  const stop = useConversationStop(projectId);
  const body = useRef<HTMLDivElement>(null);
  return (
    <ConversationSheet conversationId={conversationId} conversation={conversation} failed={failed} onStop={() => stop(conversationId)} body={body}>
      {conversation && <Transcript key={conversationId} conversation={conversation} body={body} />}
    </ConversationSheet>
  );
}

interface ConversationSheetProps {
  conversationId: string;
  /** The conversation, once read. */
  conversation: Conversation | undefined;
  /** The read failed, or its address names no conversation of the project. */
  failed: boolean;
  /** Writes the Stop of Pilot's answer in it. */
  onStop: () => Promise<void>;
  /** Its body, which scrolls. */
  body: RefObject<HTMLDivElement | null>;
  /** The transcript, once the conversation is read. */
  children: ReactNode;
}

/** The overlay around the transcript: its head, and its body, or that the conversation did not load. */
export function ConversationSheet({ conversationId, conversation, failed, onStop, body, children }: ConversationSheetProps) {
  const close = useOverlayClose();
  return (
    <Overlay
      showing={`conversation ${conversationId}`}
      titles={conversation && <Titles conversation={conversation} />}
      acts={conversation?.answering && <Stop onStop={onStop} />}
      foot={null}
      onClose={close}
      bodyRef={body}
      ownScroll
    >
      {failed ? <DidNotLoad what="The conversation" /> : children}
    </Overlay>
  );
}

function Titles({ conversation }: { conversation: Conversation }) {
  return (
    <>
      <h2 title={`Conversation ${conversation.id}`} data-testid="overlay.title">
        <Icon className="icon" aria-hidden="true" /> {label}
      </h2>
      <div className="sub" data-testid="overlay.sub">
        <EnvironmentChip name={conversation.environment.name} testId="conversation.environment" />
        {conversation.session !== null && (
          <span className="min-w-0 truncate" title={conversation.session} data-testid="conversation.session">
            · {conversation.session}
          </span>
        )}
        <span data-testid="conversation.state">· {conversation.closed_at === null ? 'Open' : 'Closed'}</span>
      </div>
    </>
  );
}

/** Stop of Pilot's answer in the conversation, at once. */
function Stop({ onStop }: { onStop: () => Promise<void> }) {
  const stopping = useStopConversation(onStop);
  return (
    <button
      type="button"
      className="btn btn-ghost btn-sm btn-icon"
      disabled={stopping.pending}
      onClick={stopping.act}
      title={PILOT.stop}
      aria-label="Stop"
      data-testid="conversation.stop"
    >
      <Square className="icon" aria-hidden="true" />
    </button>
  );
}

function Transcript({ conversation, body }: { conversation: Conversation; body: RefObject<HTMLDivElement | null> }) {
  const wrapper = useRef<HTMLDivElement>(null);
  useStickyBottom(body, wrapper, 'conversation');
  const { environment } = conversation;
  // Every message of a conversation is its caller's, whichever service user its call came as.
  const people = useMemo<ChatPeople>(() => ({ me: '', who: () => ({ name: environment.name, initials: null, slot: null }) }), [environment.name]);
  return (
    <div ref={wrapper} className="flex flex-col gap-4 text-base/[1.6]" data-testid="conversation" data-conversation={conversation.id}>
      <ChatSection chat={conversation} party={PILOT} closed="conversation" people={people} />
    </div>
  );
}
