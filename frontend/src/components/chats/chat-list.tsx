/**
 * Chat's list of chats (F178.1): off a phone at the conversation's left on the side's tint, on one a
 * page of the home across it on the page's background (F175.7), one pane in its drawn scrollbar. At
 * its top, scrolling away with the rows: the find field, "Find a chat", which the server matches over
 * every chat, Esc clearing it; off a phone New chat, which opens the picker's modal over the
 * conversation's column (F179.1), and KubeCoder's icon, which opens the Environments popup (F177.1).
 * On a phone those two stand in the page's head over the pane, in the home's form, the top bar's
 * block of colour, after "Chat", standing while the rows scroll. Under them a row per chat, by its
 * last message, newest first, twenty, then the ghost button "<n> more", which shows the next twenty;
 * with find text its matches paged the same way, and "No chat matches “<text>”" where it has none.
 * Nothing stands in the rows' place while the list's first read is under way, and "The chats did not
 * load." while its latest read failed.
 *
 * A row, a tile in the project tile's flat form (F178.2), a link to its chat's address, `#chat/<id>`
 * (F182.5), whose press opens its chat, a new entry in the browser's history: off a phone in the
 * conversation's column, the open chat's row selected as the project on screen's tile is, and on a
 * phone in a view over the list (chat-screen.tsx); a press with a key held or the middle button is
 * the browser's own, its link opened where the browser opens one. Its parts: the status mark,
 * running the tile's filled
 * dot in the success colour, pulsing only while Claude answers, stopped a muted square's outline,
 * its tooltip "Running" or "Stopped"; the title on one line, cut with an ellipsis, the whole title
 * its tooltip; the unread dot; at the right the chat's people, overlapping 21 px circles in the order
 * of their first message, each one's name their tooltip, on a phone two at most, where more than two
 * are in the chat the first person's and "+N" for the rest, their names its tooltip. Under the
 * title, muted, where the chat runs
 * (`ChatWhere`), its environment named as the fleet has it now, and at its right, under the people,
 * the time of its last message: the clock today, the weekday within the week, the day and the month
 * beyond, the full stamp its tooltip. The unread dot stands while the server says the chat holds a
 * reply the person has not seen and this page does not show it at its end (F178.5;
 * use-chat-acts.ts). Where a move of the rows moves the open chat's row, a message to it or to
 * another chat, the list scrolls as little as keeps it in view; a change of the find text is no
 * move.
 */

import { useLayoutEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type RefObject } from 'react';
import { useRouterState } from '@tanstack/react-router';
import { ChevronDown, MessageSquarePlus, Search } from 'lucide-react';
import { ChatWhere } from '@/components/chats/chat-where';
import { KubeCoderIcon } from '@/components/environments/env-icons';
import { Avatar } from '@/components/shared/avatar';
import { ScrollBar } from '@/components/shared/scroll-bar';
import { Time } from '@/components/shared/time';
import { useChatRowDot } from '@/hooks/use-chat-acts';
import { useChatList, type ChatList as Chats, type ListedChat } from '@/hooks/use-chat-list';
import { useFleet } from '@/hooks/use-fleet';
import { useToday } from '@/hooks/use-today';
import type { Fleet } from '@/lib/fleet';
import { chatHref } from '@/lib/screens';
import { cn } from '@/lib/utils';
import { chatStatusMark } from '@/lib/utils/status-labels';
import { rowFormat } from '@/lib/utils/time-format';

interface ChatListProps {
  /** On a phone, a page of the home. */
  phone: boolean;
  /** The chat open in the conversation's column, by its id; none for a new chat and on a phone. */
  open: string | null;
  newChat: RefObject<HTMLButtonElement | null>;
  environments: RefObject<HTMLButtonElement | null>;
  /** Whether the picker's modal is open, New chat's. */
  picking: boolean;
  /** Whether the Environments popup is open, KubeCoder's icon's. */
  popup: boolean;
  onNewChat: () => void;
  onEnvironments: () => void;
  /** A row's press, which opens its chat. */
  onOpen: (chatId: string) => void;
}

export function ChatList({ phone, open, newChat, environments, picking, popup, onNewChat, onEnvironments, onOpen }: ChatListProps) {
  const [find, setFind] = useState('');
  const list = useChatList(find);
  const pane = useRef<HTMLDivElement>(null);

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key !== 'Escape' || find === '') return;
    event.preventDefault();
    event.stopPropagation();
    setFind('');
  };

  const buttons = (
    <>
      <button
        ref={newChat}
        type="button"
        className="btn btn-ghost btn-icon cl-new"
        onClick={onNewChat}
        title="New chat"
        aria-label="New chat"
        aria-haspopup="dialog"
        aria-expanded={picking}
        data-testid="chats.list.new"
      >
        <MessageSquarePlus className="icon" aria-hidden="true" />
      </button>
      <button
        ref={environments}
        type="button"
        className={cn('btn btn-ghost btn-icon ek-open', popup && 'on')}
        onClick={onEnvironments}
        title="Environments"
        aria-label="Environments"
        aria-haspopup="dialog"
        aria-expanded={popup}
        data-testid="chats.list.envs"
      >
        <KubeCoderIcon />
      </button>
    </>
  );

  return (
    <aside className="cl" aria-label="Chats" data-testid="chats.list">
      {phone && (
        <div className="home-head cl-top" data-testid="chats.list.head">
          <h1>Chat</h1>
          <span className="grow" />
          {buttons}
        </div>
      )}
      <div className="scroll-frame">
        <div ref={pane} className="cl-scroll scroll-view">
          <div className="cl-head">
            <label className="find">
              <Search className="icon" aria-hidden="true" />
              <input
                type="text"
                placeholder="Find a chat"
                aria-label="Find a chat"
                autoComplete="off"
                spellCheck={false}
                value={find}
                onChange={(event) => setFind(event.target.value)}
                onKeyDown={onKeyDown}
                data-testid="chats.list.find"
              />
            </label>
            {!phone && buttons}
          </div>
          <Rows list={list} phone={phone} open={open} pane={pane} onOpen={onOpen} />
        </div>
        <ScrollBar view={pane} testId="chats.list.scrollbar" />
      </div>
    </aside>
  );
}

interface RowsProps {
  list: Chats;
  phone: boolean;
  open: string | null;
  /** The pane the rows scroll in. */
  pane: RefObject<HTMLDivElement | null>;
  onOpen: (chatId: string) => void;
}

function Rows({ list, phone, open, pane, onOpen }: RowsProps) {
  const today = useToday();
  const fleet = useFleet();
  const href = useRouterState({ select: (state) => state.location.href });
  useOpenRowInView(list, open, pane);
  const go = (event: MouseEvent, chatId: string) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (chatId !== open) onOpen(chatId);
  };
  if (list.failed) {
    return (
      <p className="cl-none" data-testid="chats.list.failed">
        The chats did not load.
      </p>
    );
  }
  if (list.chats === undefined) return null;
  return (
    <>
      <div className="cl-rows" data-testid="chats.list.rows">
        {list.chats.map((chat) => (
          <ChatRow
            key={chat.id}
            chat={chat}
            href={chatHref(href, chat.id)}
            open={chat.id === open}
            onOpen={(event) => go(event, chat.id)}
            phone={phone}
            fleet={fleet}
            today={today}
          />
        ))}
      </div>
      {list.more > 0 && (
        <button type="button" className="btn btn-ghost btn-sm cl-more" onClick={list.showMore} data-testid="chats.list.more">
          <ChevronDown className="icon" aria-hidden="true" />
          {list.more} more
        </button>
      )}
      {list.chats.length === 0 && list.found !== '' && (
        <p className="cl-none" data-testid="chats.list.none">
          No chat matches “{list.found}”
        </p>
      )}
    </>
  );
}

/** Where a move of the rows moved the open chat's row, scrolls the pane as little as keeps it in view. */
function useOpenRowInView(list: Chats, open: string | null, pane: RefObject<HTMLDivElement | null>): void {
  const at = list.chats?.findIndex((chat) => chat.id === open) ?? -1;
  const was = useRef({ open, found: list.found, at });
  useLayoutEffect(() => {
    const before = was.current;
    was.current = { open, found: list.found, at };
    if (at < 0 || before.at === at || before.open !== open || before.found !== list.found) return;
    const view = pane.current!;
    const row = view.querySelector(`[data-chat-id="${open}"]`)!.getBoundingClientRect();
    const frame = view.getBoundingClientRect();
    if (row.top < frame.top) view.scrollBy({ top: row.top - frame.top });
    else if (row.bottom > frame.bottom) view.scrollBy({ top: row.bottom - frame.bottom });
  }, [open, list.found, at, pane]);
}

interface ChatRowProps {
  chat: ListedChat;
  href: string;
  /** It is the open chat's. */
  open: boolean;
  onOpen: (event: MouseEvent) => void;
  phone: boolean;
  fleet: Fleet | undefined;
  today: string;
}

function ChatRow({ chat, href, open, onOpen, phone, fleet, today }: ChatRowProps) {
  const mark = chatStatusMark(chat.running);
  const unread = useChatRowDot(chat.id, chat.unread);
  const Icon = mark.icon;
  return (
    <a
      className="cl-row"
      href={href}
      onClick={onOpen}
      aria-current={open ? 'page' : undefined}
      data-chat-id={chat.id}
      data-testid="chats.list.row"
    >
      <span className="cl-line">
        <span
          className={cn('cl-mark', chat.running ? 'running' : 'stopped', chat.running && chat.answering && 'answering')}
          role="img"
          aria-label={mark.label}
          title={mark.label}
          data-testid="chats.list.row.mark"
        >
          <Icon className="icon" aria-hidden="true" />
        </span>
        <span className="cl-title" title={chat.title} data-testid="chats.list.row.title">
          {chat.title}
        </span>
        {unread && <span className="unread" role="img" aria-label="Unread reply" data-testid="chats.list.row.unread" />}
        <People people={chat.people} phone={phone} />
      </span>
      <span className="cl-sub">
        <ChatWhere chat={chat} fleet={fleet} className="cl-where" testId="chats.list.row.where" />
        <span className="cl-time">
          <Time at={chat.last_message_at} format={rowFormat(chat.last_message_at, today)} testId="chats.list.row.time" />
        </span>
      </span>
    </a>
  );
}

/** The most a row shows on a phone: where more are in the chat, the first person's and "+N". */
const PHONE_PEOPLE = 2;

/** A row's people, in the order of their first message. */
function People({ people, phone }: { people: ListedChat['people']; phone: boolean }) {
  const shown = phone && people.length > PHONE_PEOPLE ? people.slice(0, 1) : people;
  const rest = people.slice(shown.length);
  return (
    <span className="cl-people" role="group" aria-label="Who is in this chat" data-testid="chats.list.row.people">
      {shown.map((person) => (
        <Avatar key={person.handle} who={{ name: person.name, initials: person.initials, slot: person.avatar_slot }} size="xs" />
      ))}
      {rest.length > 0 && (
        <span className="avatar xs" title={rest.map((person) => person.name).join(', ')} data-testid="chats.list.row.people.more">
          +{rest.length}
        </span>
      )}
    </span>
  );
}
