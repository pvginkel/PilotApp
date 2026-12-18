/**
 * A chat of Chat's open in the conversation's column, at its address, `#chat/<id>` (F182.5).
 *
 * Its head (F178.3): the title, semibold on one line in the list's title size, the whole its
 * tooltip, and under it, muted, the row's second line (`ChatWhere`), 2 px under the title in the
 * row's line height; no time, no status words, no person and no button.
 *
 * Its messages (F178.4), in the project chat's forms, across the column of the timeline's width
 * (`ChatColumn`): the chat's whole history from its first message, one session's transcript per
 * run in their order (design 7 decision 6), each run's records drawn as a project chat's are
 * (`ChatRecords`), through its closes and resumes, the Stopped and Resumed dividers where its runs
 * closed and resumed (F180.2, F180.3), the date dividers over its first message and where the day
 * turns. Whose face answers: Claude in a chat in an environment, its replies closing on Claude's
 * mark, Pilot in a chat with Pilot, on Pilot's avatar (F181.7). Every viewer streams it, another
 * person's message and the reply to it coming to them as to the sender, and the column sticks to
 * its end while a reply grows (use-sticky-bottom.ts). Nothing stands in it until the chat and its
 * transcript are first read, and "The chat did not load." while the latest read of either failed.
 */

import { useMemo, useRef } from 'react';
import { ChatColumn } from '@/components/chat/chat-column';
import { ChatRecords } from '@/components/chat/chat-section';
import { CLAUDE, PILOT } from '@/components/chat/party';
import { chatPeople, type ChatPeople } from '@/components/chat/people';
import { ChatWhere } from '@/components/chats/chat-where';
import { useSseContext } from '@/contexts/sse-context';
import { useChatTranscript, type ChatTranscript } from '@/hooks/use-chat-transcript';
import { useFleet } from '@/hooks/use-fleet';
import { useOpenChat, type OpenChat } from '@/hooks/use-open-chat';
import { usePerson } from '@/hooks/use-self';
import { useStickyBottom } from '@/hooks/use-sticky-bottom';
import { dayKey } from '@/lib/chat/format';
import type { ChatRecord } from '@/lib/chat/records';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';

/** The open chat's titles in the conversation's head. */
export function ChatTitles({ chatId }: { chatId: string }) {
  const { chat } = useOpenChat(chatId);
  const fleet = useFleet();
  return (
    <div className="cv-titles">
      <h1 className="cv-title" title={chat?.title} data-testid="chats.title">
        {chat?.title}
      </h1>
      {chat === undefined ? (
        <div className="cv-line cv-where" data-testid="chats.line" />
      ) : (
        <ChatWhere chat={chat} fleet={fleet} className="cv-line cv-where" testId="chats.line" />
      )}
    </div>
  );
}

const NO_PEOPLE: OpenChat['people'] = [];

/** The open chat's transcript, under its head. */
export function ChatConversation({ chatId }: { chatId: string }) {
  const { chat, failed } = useOpenChat(chatId);
  const transcript = useChatTranscript(chatId);
  const person = usePerson();
  const members = chat?.people ?? NO_PEOPLE;
  const people = useMemo(() => chatPeople(person, members), [person, members]);
  const container = useRef<HTMLDivElement>(null);
  const wrapper = useRef<HTMLDivElement>(null);
  useStickyBottom(container, wrapper, 'chats.chat');
  const { isConnected } = useSseContext();
  useUiStateInstrumentation('chats.chat', {
    isLoading: transcript.status !== 'open',
    getReadyMetadata: () => ({ chat: chatId, live: isConnected, runs: transcript.runs.length }),
  });

  return (
    <ChatColumn home="feed" covered={false} container={container} wrapper={wrapper} composer={null} testId="chats.chat">
      {failed || transcript.failed ? (
        <p className="mx-2 my-auto text-center text-base/[1.6] text-muted-foreground" data-testid="chat.failed">
          The chat did not load.
        </p>
      ) : (
        chat !== undefined && transcript.read && <Runs chat={chat} transcript={transcript} people={people} />
      )}
    </ChatColumn>
  );
}

interface RunsProps {
  chat: OpenChat;
  transcript: ChatTranscript;
  people: ChatPeople;
}

/** Each run's records in order, the day of the last message before it carried over. */
function Runs({ chat, transcript, people }: RunsProps) {
  const party = chat.kind === 'pilot' ? PILOT : CLAUDE;
  const { runs, streams } = transcript;
  let dayBefore: string | null = null;
  return runs.map((run, index) => {
    const stream = streams[run.id]!;
    const before = dayBefore;
    dayBefore = lastDay(stream.records) ?? dayBefore;
    // The latest run is the one open, if any is: its party answers while the chat says so.
    const answering = index === runs.length - 1 && run.closed_at === null && chat.answering;
    return (
      <ChatRecords
        key={run.id}
        chat={{ id: run.id, answering, closed_at: run.closed_at }}
        stream={stream}
        party={party}
        closed="stopped"
        people={people}
        dayBefore={before}
        resumed={run.resumes ? run.opened_at : undefined}
      />
    );
  });
}

/** The day of a run's last message, by `dayKey`; none where it has none. */
function lastDay(records: readonly ChatRecord[]): string | null {
  for (let index = records.length - 1; index >= 0; index--) {
    const record = records[index]!;
    if (record.kind === 'send') return dayKey(record.at);
  }
  return null;
}
