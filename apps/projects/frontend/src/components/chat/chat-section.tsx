/**
 * One chat as the Chat tab shows it (F38.2, F40): its records streamed from the first while it
 * shows (F40.3), as the view builds them — each person's message, the party's reply to it, the cue
 * while the party answers — a date divider over its first message and over each the day turns at,
 * the phantom on its turn in flight, and the line where it closed (F130.1). What comes live fades
 * in, what loads does not. A turn its records leave open ended when the party no longer answers.
 * Its use gives the party and the line it draws where it closed. The latest chat its composer
 * sends to is given the messages sent from this page that no record shows yet (use-stand-ins.ts):
 * open, it shows them at its end, and a record that brings one takes its place, with no fade.
 * Asked to go to one of its records, it finds the message of the turn holding it once its stream has
 * read that far: the latest message at or before it (F42.3).
 * A conversation of a calling session's reads so too (F150.24; conversation-overlay.tsx): its
 * caller's messages, Pilot's replies, and the line where it closed, "Conversation closed".
 *
 * A run of a chat of Chat's draws its records the same way from the stream its chat's transcript
 * holds for it (`ChatRecords`; chat-conversation.tsx): the day of the run before carried over, so
 * that a divider stands only where the day turns, the run's close the Stopped divider (F180.2), and
 * a run that resumes the chat the Resumed divider under its first message (F180.3).
 */

import { Fragment, useLayoutEffect, useMemo, useRef } from 'react';
import { useSseContext } from '@/contexts/sse-context';
import { useChatStream } from '@/hooks/use-chat-stream';
import { landings, standInLanded, streamHolds, tookStandInsPlace, type StandIn } from '@/hooks/use-stand-ins';
import { useSessionTransport } from '@/hooks/use-session-transport';
import { day, dayKey } from '@/lib/chat/format';
import type { ChatStreamState } from '@/lib/chat/stream-state';
import { buildChatView } from '@/lib/chat/view';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';
import type { Party } from './party';
import type { ChatPeople } from './people';
import { PersonMessage, StandIns } from './person-message';
import { Reply } from './reply';
import { DateDivider, RunDivider, SessionSeparator, type ClosedLine } from './session-separator';

/** A chat, a conversation or a run of a chat of Chat's, by its session: whether its party answers in it, and its close. */
interface Section {
  id: string;
  answering: boolean;
  closed_at: string | null;
}

export interface ChatSectionProps {
  chat: Section;
  /** Who answers in it. */
  party: Party;
  /** The line it draws where it closed. */
  closed: ClosedLine;
  people: ChatPeople;
  /** The number of a record of the chat to go to: `onFound` is given the message of its turn, and that message's number, and answers what calls its going there off. */
  goTo?: number;
  onFound?: (message: HTMLElement, seq: number) => () => void;
  /** The messages flashing, by `messageKey`, and the end of one's flash. */
  flashing?: ReadonlySet<string>;
  onFlashed?: (key: string) => void;
  /** The stand-ins of its composer, where it is the latest chat that composer sends to. */
  standIns?: readonly StandIn[];
}

interface ChatRecordsProps extends ChatSectionProps {
  stream: ChatStreamState;
  /** The day of the last message before it, by `dayKey`: none where it opens the transcript. */
  dayBefore?: string | null;
  /** Where it resumes a chat of Chat's, when: the Resumed divider under its first message. */
  resumed?: string;
}

const NO_STAND_INS: readonly StandIn[] = [];

/** The key a message of a chat flashes by. */
export const messageKey = (chatId: string, seq: number) => `${chatId}:${seq}`;

/** A Session's chat, its records streamed from its own stream. */
export function ChatSection(props: ChatSectionProps) {
  const { isConnected } = useSseContext();
  const stream = useChatStream(useSessionTransport(), props.chat.id);
  useUiStateInstrumentation('chat.section', {
    isLoading: stream.status === 'connecting' || stream.status === 'dropped',
    getReadyMetadata: () => ({ chat: props.chat.id, live: isConnected, lastSeq: stream.lastSeq }),
  });
  return <ChatRecords {...props} stream={stream} />;
}

/** A chat's records from its stream, as the view draws them. */
export function ChatRecords({
  chat,
  stream,
  party,
  closed,
  people,
  goTo,
  onFound,
  flashing,
  onFlashed,
  standIns = NO_STAND_INS,
  dayBefore = null,
  resumed,
}: ChatRecordsProps) {
  const items = useMemo(
    () => buildChatView(chat.id, stream.records, { running: chat.answering }),
    [chat.id, stream.records, chat.answering],
  );
  const last = items.at(-1);
  const fresh = (seq: number) => stream.liveFrom !== null && seq >= stream.liveFrom;

  const landing = useMemo(() => landings(standIns, chat.id, stream.records, people.me), [standIns, chat.id, stream.records, people.me]);
  // Before the paint, so that no frame shows a message twice.
  useLayoutEffect(() => {
    streamHolds(chat.id, stream.lastSeq);
    for (const [seq, standIn] of landing) standInLanded(standIn.id, chat.id, seq);
  }, [chat.id, stream.lastSeq, landing]);
  const stoodIn = (seq: number) => landing.has(seq) || tookStandInsPlace(chat.id, seq);
  const waiting = standIns.filter((standIn) => ![...landing.values()].includes(standIn));

  let target: number | null = null;
  if (goTo !== undefined && stream.lastSeq >= goTo) {
    for (const item of items) {
      if (item.kind === 'turn' && item.turn.person !== undefined && item.turn.person.seq <= goTo) target = item.turn.person.seq;
    }
  }
  const targetMessage = useRef<HTMLElement>(null);
  useLayoutEffect(() => (target === null ? undefined : onFound?.(targetMessage.current!, target)), [target, onFound]);

  // A turn's day, by its message's time where it has one: the turns a divider stands over.
  const dividers = new Set<string>();
  let shownDay = dayBefore;
  for (const item of items) {
    if (item.kind !== 'turn') continue;
    const turnDay = dayKey(item.turn.person?.at ?? item.turn.startedAt);
    if (turnDay !== shownDay) dividers.add(item.key);
    shownDay = turnDay;
  }
  const first = items.find((item) => item.kind === 'turn');

  return (
    <>
      {items.map((item) => {
        if (item.kind === 'closed') return <SessionSeparator key={item.key} at={item.at} cause={item.cause} line={closed} />;
        const { turn } = item;
        const { person } = turn;
        const at = person?.at ?? turn.startedAt;
        const replied = turn.steps.length > 0 || turn.state !== 'done' || turn.comingUp !== null;
        return (
          <Fragment key={item.key}>
            {dividers.has(item.key) && <DateDivider label={day(at)} />}
            {person && (
              <PersonMessage
                ref={person.seq === target ? targetMessage : undefined}
                record={person}
                fresh={fresh(person.seq) && !stoodIn(person.seq)}
                people={people}
                flash={flashing?.has(messageKey(chat.id, person.seq))}
                onFlashed={() => onFlashed?.(messageKey(chat.id, person.seq))}
              />
            )}
            {item === first && resumed !== undefined && <RunDivider words="Resumed" at={resumed} testId="chat.resumed" />}
            {replied && (
              <Reply
                sessionId={chat.id}
                party={party}
                turn={turn}
                phantom={item === last && turn.state === 'running' ? stream.phantom : null}
                liveFrom={stream.liveFrom}
                streamed={stream.streamed}
              />
            )}
          </Fragment>
        );
      })}
      {chat.closed_at === null && <StandIns standIns={waiting} people={people} after={shownDay} />}
    </>
  );
}
