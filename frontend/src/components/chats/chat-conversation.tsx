/**
 * A chat of Chat's open in the conversation's column, at its address, `#chat/<id>` (F182.5).
 *
 * Its head (F178.3): the title, semibold on one line in the list's title size, the whole its
 * tooltip, and under it, muted, the row's second line (`ChatWhere`), 2 px under the title in the
 * row's line height; no time, no status words, no person and no button. On a phone, in its view's
 * head, the row's status mark stands before the title on its line (`ChatMark`), and the second
 * line under it is lined up with the title.
 *
 * Its messages (F178.4), in the project chat's forms, across the column of the timeline's width
 * (`ChatColumn`): the chat's whole history from its first message, one session's transcript per
 * run in their order (design 7 decision 6), each run's records drawn as a project chat's are
 * (`ChatRecords`), through its closes and resumes, the Stopped and Resumed dividers where its runs
 * closed and resumed (F180.2, F180.3), the date dividers over its first message and where the day
 * turns. Whose face answers: Claude in a chat in an environment, its replies closing on Claude's
 * mark, Pilot in a chat with Pilot, on Pilot's avatar (F181.7). Every viewer streams it, another
 * person's message and the reply to it coming to them as to the sender, and the column sticks to
 * its end while a reply grows (use-sticky-bottom.ts). Nothing but this page's messages on their way
 * stands in it until the chat and its transcript are first read, a new chat's first among them
 * (new-chat.tsx), and "The chat did not load." while the latest read of either failed. A chat
 * Pilot does not hold shows nothing, the screen reading its address as `#chat/` (chat-screen.tsx).
 *
 * Its composer (`ChatComposer`, F178.6) lies over the column's foot once the chat is read. A
 * message sent from it stands at the transcript's end from its Send, in the latest run while that
 * is open, else after the last run, where it opens the next, until its record takes its place
 * (use-stand-ins.ts), and takes the column back to its end. Shown at its end, the page visible and
 * Chat's screen in view, the chat is seen (F178.5; use-chat-acts.ts). A chat whose environment is
 * gone has its bar over the composer, whose button opens the picker on its repository's
 * environments as the modal over the column (F180.5, F176.10; gone-environment.tsx), on a phone as a
 * view of its own over the chat's (F176.12), under which the chat lies out of sight, keeping its
 * scroll, and is not seen; the picker closes as the chat's environment is no longer gone.
 */

import { useEffect, useMemo, useRef } from 'react';
import { ChatColumn } from '@/components/chat/chat-column';
import { ChatRecords } from '@/components/chat/chat-section';
import { CLAUDE, PILOT } from '@/components/chat/party';
import { chatPeople, type ChatPeople } from '@/components/chat/people';
import { StandIns } from '@/components/chat/person-message';
import { ChatComposer } from '@/components/chats/chat-composer';
import { ChatMark } from '@/components/chats/chat-mark';
import { ChatWhere } from '@/components/chats/chat-where';
import { GonePicker } from '@/components/chats/gone-environment';
import { useSseContext } from '@/contexts/sse-context';
import { chatComposerKey, useChatSeen } from '@/hooks/use-chat-acts';
import { useChatEnd, type ChatReads } from '@/hooks/use-chat-end';
import { useChatTranscript, type ChatTranscript } from '@/hooks/use-chat-transcript';
import { useFleet } from '@/hooks/use-fleet';
import { goneEnvironment, useOpenChat, type OpenChat } from '@/hooks/use-open-chat';
import { usePhone } from '@/hooks/use-phone';
import { usePerson } from '@/hooks/use-self';
import { useStandIns, type StandIn } from '@/hooks/use-stand-ins';
import { dayKey } from '@/lib/chat/format';
import type { ChatRecord } from '@/lib/chat/records';
import type { Fleet } from '@/lib/fleet';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';
import { cn } from '@/lib/utils';

/** The open chat's titles in the conversation's head; `marked`, on a phone, its status mark before the title. */
export function ChatTitles({ chatId, marked }: { chatId: string; marked: boolean }) {
  const { chat } = useOpenChat(chatId);
  const fleet = useFleet();
  return <ChatTitleLines chat={chat} fleet={fleet} marked={marked} />;
}

interface ChatTitleLinesProps {
  /** The chat as read, undefined until then. */
  chat: OpenChat | undefined;
  fleet: Fleet | undefined;
  marked: boolean;
}

/** Those titles themselves: the chat's title over its row's second line, both empty until it is read. */
export function ChatTitleLines({ chat, fleet, marked }: ChatTitleLinesProps) {
  const line = cn('cv-line cv-where', marked && 'marked');
  return (
    <div className="cv-titles">
      <div className="cv-title-row">
        {marked && chat !== undefined && <ChatMark chat={chat} testId="chats.mark" />}
        <h1 className="cv-title" title={chat?.title} data-testid="chats.title">
          {chat?.title}
        </h1>
      </div>
      {chat === undefined ? <div className={line} data-testid="chats.line" /> : <ChatWhere chat={chat} fleet={fleet} className={line} testId="chats.line" />}
    </div>
  );
}

const NO_PEOPLE: OpenChat['people'] = [];

interface ChatConversationProps {
  chatId: string;
  /** The picker of a chat whose environment is gone stands: off a phone over the column, on one a view over the chat's. */
  picking: boolean;
  /** Opens that picker, or closes it. */
  onPicking: (picking: boolean) => void;
  /** Told once the chat's read says whether Pilot holds it. */
  onHeld: (chatId: string, held: boolean) => void;
}

/** The open chat's transcript, under its head. */
export function ChatConversation({ chatId, picking, onPicking, onHeld }: ChatConversationProps) {
  const { chat, failed, notHeld } = useOpenChat(chatId);
  // On a phone the picker's view lies over the chat.
  const covered = usePhone() && picking;
  const held = notHeld ? false : chat !== undefined ? true : null;
  useEffect(() => {
    if (held !== null) onHeld(chatId, held);
  }, [chatId, held, onHeld]);
  const gone = chat === undefined ? null : goneEnvironment(chat);
  const pickButton = useRef<HTMLButtonElement>(null);
  const transcript = useChatTranscript(chatId);
  const person = usePerson();
  const members = chat?.people ?? NO_PEOPLE;
  const people = useMemo(() => chatPeople(person, members), [person, members]);
  const standIns = useStandIns(chatComposerKey(chatId));
  const { container, wrapper, stick, atEnd } = useChatEnd({ chat, failed, transcript }, covered);
  useChatSeen(chatId, atEnd, chat?.unread === true);
  const { isConnected } = useSseContext();
  useUiStateInstrumentation('chats.chat', {
    isLoading: transcript.status !== 'open',
    getReadyMetadata: () => ({ chat: chatId, live: isConnected, runs: transcript.runs.length }),
  });
  // Bound meanwhile, by this page's pick or another's: the picker goes with the bar. A chat still
  // loading is not bound, so that a reload of the picker's view keeps it.
  const bound = picking && gone === null && (chat !== undefined || failed);
  useEffect(() => {
    if (bound) onPicking(false);
  }, [bound, onPicking]);

  return (
    <>
      <ChatColumn
        home="feed"
        covered={covered}
        container={container}
        wrapper={wrapper}
        composer={chat === undefined ? null : <ChatComposer chat={chat} onSent={stick} picking={picking} onPick={() => onPicking(true)} pickButton={pickButton} />}
        testId="chats.chat"
      >
        {notHeld ? null : <ChatHistory chat={chat} failed={failed} transcript={transcript} people={people} standIns={standIns} />}
      </ChatColumn>
      {picking && gone !== null && (
        <GonePicker chatId={chatId} environment={gone} onClose={() => onPicking(false)} opener={(target) => pickButton.current!.contains(target)} />
      )}
    </>
  );
}

interface ChatHistoryProps extends ChatReads {
  people: ChatPeople;
  /** The messages sent from this page that no record shows yet. */
  standIns: readonly StandIn[];
}

/** What stands in the column by the chat's reads: this page's messages on their way until both land, then its runs, and the failed line while the latest of either failed. */
export function ChatHistory({ chat, failed, transcript, people, standIns }: ChatHistoryProps) {
  if (failed || transcript.failed) {
    return (
      <p className="mx-2 my-auto text-center text-base/[1.6] text-muted-foreground" data-testid="chat.failed">
        The chat did not load.
      </p>
    );
  }
  if (chat === undefined || !transcript.read) return <StandIns standIns={standIns} people={people} after={null} />;
  return <Runs chat={chat} transcript={transcript} people={people} standIns={standIns} />;
}

interface RunsProps {
  chat: OpenChat;
  transcript: ChatTranscript;
  people: ChatPeople;
  /** The messages sent from this page that no record shows yet. */
  standIns: readonly StandIn[];
}

/**
 * Each run's records in order, the day of the last message before it carried over; the messages
 * standing from their Send in the latest run while it is open, else after the last run.
 */
function Runs({ chat, transcript, people, standIns }: RunsProps) {
  const party = chat.kind === 'pilot' ? PILOT : CLAUDE;
  const { runs, streams } = transcript;
  // A message goes to the latest run while it is open, and opens the next otherwise.
  const latest = runs.at(-1);
  const opens = latest === undefined || latest.closed_at !== null;
  // The day of the last message before each run, and after the last.
  const before: (string | null)[] = [];
  let day: string | null = null;
  for (const run of runs) {
    before.push(day);
    day = lastDay(streams[run.id]!.records) ?? day;
  }
  return (
    <>
      {runs.map((run, index) => {
        // The latest run is the one open, if any is: its party answers while the chat says so.
        const open = run === latest && !opens;
        return (
          <ChatRecords
            key={run.id}
            chat={{ id: run.id, answering: open && chat.answering, closed_at: run.closed_at }}
            stream={streams[run.id]!}
            party={party}
            closed="stopped"
            people={people}
            dayBefore={before[index]}
            resumed={run.resumes ? run.opened_at : undefined}
            standIns={open ? standIns : undefined}
          />
        );
      })}
      {opens && <StandIns standIns={standIns} people={people} after={day} />}
    </>
  );
}

/** The day of a run's last message, by `dayKey`; none where it has none. */
function lastDay(records: readonly ChatRecord[]): string | null {
  for (let index = records.length - 1; index >= 0; index--) {
    const record = records[index]!;
    if (record.kind === 'send') return dayKey(record.at);
  }
  return null;
}
