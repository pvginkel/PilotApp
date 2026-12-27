/**
 * A conversation with Pilot on its project's timeline (F150.24): a session outside Pilot talking to
 * Pilot about the project, standing where it opened, never moving (rows.ts). It is no item and
 * never an ask: it counts in no badge and in no "N open above", and has no Undo. While it is open
 * it is a box as a running work item's (work.tsx): its head the conversation's icon and
 * "Conversation", the caller's environment in a work item's env chip (environment-chip.tsx), the
 * session where the call named one, and while Pilot answers the pulse with the running time of the
 * turn it answers and Stop, a chat's, any person's and taken at once with no question first (F44); its
 * title under the head. Once closed it is a done item's line (F13.1), never a quiet one: its icon,
 * its title and the time it closed, Open under the mouse (F13.8). Its title and Open open its
 * transcript at its address (conversation-overlay.tsx); on a phone Open leaves the line, and a tap
 * on it anywhere but on a control of its own opens the transcript (F13.9). The box does not fold,
 * and neither carries Discuss.
 */

import type { AnimationEvent, MouseEvent, ReactNode } from 'react';
import { Link, useNavigate } from '@tanstack/react-router';
import { ScrollText, Square } from 'lucide-react';
import { PILOT } from '@/components/chat/party';
import { BusyIcon } from '@/components/shared/busy-icon';
import { EnvironmentChip } from '@/components/shared/environment-chip';
import { LinkedText } from '@/components/shared/linked-text';
import { Time } from '@/components/shared/time';
import { Dotted } from '@/components/timeline/item-head';
import { CONVERSATION } from '@/components/timeline/kinds';
import { onControl } from '@/components/timeline/line-tap';
import { Live } from '@/components/timeline/work';
import { useStopConversation } from '@/hooks/use-conversations';
import { useTabReplace } from '@/hooks/use-doc-tabs';
import { usePhone } from '@/hooks/use-phone';
import { useShownProject } from '@/hooks/use-project-address';
import type { TimelineConversation } from '@/hooks/use-timeline';
import { cn } from '@/lib/utils';

const { icon: Icon, label } = CONVERSATION;

interface ConversationItemProps {
  conversation: TimelineConversation;
  /** Newly arrived: it flashes once. */
  fresh: boolean;
  onFlashed: () => void;
  /** Writes the Stop of Pilot's answer in it, and is refused where the record refuses it. */
  onStop: (conversationId: string) => Promise<void>;
}

export function ConversationItem({ conversation, fresh, onFlashed, onStop }: ConversationItemProps) {
  const closedAt = conversation.closed_at;
  const flashed = (event: AnimationEvent) => event.target === event.currentTarget && onFlashed();
  return (
    <article
      className={cn('item', closedAt === null ? 'open' : 'collapsed', fresh && 'fresh')}
      onAnimationEnd={flashed}
      data-testid="timeline.conversation"
      data-conversation-id={conversation.id}
      data-state={closedAt === null ? 'open' : 'closed'}
    >
      {closedAt === null ? <Box conversation={conversation} onStop={onStop} /> : <ClosedLine conversation={conversation} closedAt={closedAt} />}
    </article>
  );
}

function Box({ conversation, onStop }: Pick<ConversationItemProps, 'conversation' | 'onStop'>) {
  return (
    <div className="item-body">
      <div className="item-head conversation-head" data-testid="timeline.conversation.head">
        <span className="kind" data-testid="timeline.conversation.kind">
          <Icon className="icon" aria-hidden="true" />
          {label}
        </span>
        <EnvironmentChip name={conversation.environment.name} testId="timeline.conversation.environment" />
        {conversation.session !== null && (
          <Dotted>
            <span className="min-w-0 truncate" title={conversation.session} data-testid="timeline.conversation.session">
              {conversation.session}
            </span>
          </Dotted>
        )}
        {conversation.answering && <Live since={conversation.answering_since} scope="timeline.conversation" />}
        {conversation.answering && <Stop onStop={() => onStop(conversation.id)} />}
      </div>
      <div className="item-title" title={conversation.title}>
        <ToTranscript conversationId={conversation.id} className="title" testId="timeline.conversation.title">
          <LinkedText text={conversation.title} nested />
        </ToTranscript>
      </div>
    </div>
  );
}

/** Stop of Pilot's answer in the conversation, at once. */
function Stop({ onStop }: { onStop: () => Promise<void> }) {
  const stopping = useStopConversation(onStop);
  return (
    <button
      type="button"
      className="btn btn-ghost btn-sm btn-icon conversation-stop"
      disabled={stopping.pending}
      onClick={stopping.act}
      title={PILOT.stop}
      aria-label="Stop"
      data-testid="timeline.conversation.stop"
    >
      <BusyIcon busy={stopping.pending}>
        <Square className="icon" aria-hidden="true" />
      </BusyIcon>
    </button>
  );
}

function ClosedLine({ conversation, closedAt }: { conversation: TimelineConversation; closedAt: string }) {
  const phone = usePhone();
  const openTranscript = useOpenTranscript(conversation.id);
  return (
    <div className="line" onClick={phone ? openTranscript : undefined} data-testid="timeline.conversation.line">
      <span className="kind-icon" data-testid="timeline.conversation.line.kind">
        <Icon className="icon" aria-hidden="true" />
      </span>
      <ToTranscript conversationId={conversation.id} className="title" title={conversation.title} testId="timeline.conversation.line.title">
        <LinkedText text={conversation.title} nested />
      </ToTranscript>
      <span className="line-acts">
        {!phone && (
          <ToTranscript
            conversationId={conversation.id}
            className="btn btn-ghost btn-sm btn-icon"
            title="Open the transcript"
            label="Open"
            testId="timeline.conversation.line.open"
          >
            <ScrollText className="icon" aria-hidden="true" />
          </ToTranscript>
        )}
      </span>
      <Time at={closedAt} format="clock" testId="timeline.conversation.line.time" />
    </div>
  );
}

interface ToTranscriptProps {
  conversationId: string;
  className: string;
  title?: string;
  label?: string;
  testId: string;
  children: ReactNode;
}

/** A link to the conversation's transcript, at its address under the project's. */
function ToTranscript({ conversationId, className, title, label, testId, children }: ToTranscriptProps) {
  const { address } = useShownProject();
  const replace = useTabReplace();
  return (
    <Link
      to="/projects/$address/conversations/$conversationId"
      params={{ address, conversationId }}
      replace={replace}
      className={className}
      title={title}
      aria-label={label}
      data-testid={testId}
    >
      {children}
    </Link>
  );
}

/** A tap on the line, on a phone: the transcript, unless the tap is on a control of its own (F13.9). */
function useOpenTranscript(conversationId: string) {
  const { address } = useShownProject();
  const navigate = useNavigate();
  return (event: MouseEvent) => {
    if (onControl(event)) return;
    void navigate({ to: '/projects/$address/conversations/$conversationId', params: { address, conversationId } });
  };
}
