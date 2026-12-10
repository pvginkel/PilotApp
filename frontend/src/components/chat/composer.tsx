/**
 * A session's composer (F44; the chat mockup's decision 7; design 7 decision 6): the growing field
 * (F115), to five lines, Enter breaking the line and Ctrl+Enter (Cmd+Enter) sending (F110), and
 * Send beside it, disabled while the field is empty and while a message is on its way. Send takes
 * the words out of the field at once, to stand at the chat's end as the message (use-stand-ins.ts);
 * the field takes the next message meanwhile. A send the server refuses puts them back, what was
 * typed since under the words. While the party answers, Send's place is Stop, whoever sent the
 * message, ending the turn where it is; the field does not wait. The focus stays in the field after
 * Send and after Stop. Its words are kept in the browser until the server takes them (F133, D171).
 * Its use gives the key its words and its stand-ins are kept by, the send and the stop, and the
 * party, whom the field and Stop name. It lies over the chat's foot with no divider, the chat
 * scrolling under its frosted glass (mockup M3; `ChatColumn`, panel.css).
 */

import type { MouseEvent, ReactNode, RefObject } from 'react';
import { SendHorizontal, Square } from 'lucide-react';
import { TextField } from '@/components/shared/text-field';
import { standInFor, standInRefused, standInTaken, useSendOnWay } from '@/hooks/use-stand-ins';
import { useUnsentText } from '@/hooks/use-unsent-text';
import { quoteTag, type QuoteRef } from '@/lib/chat/quotes';
import { cn } from '@/lib/utils';
import type { ChatHome } from './chat-empty-state';
import type { Party } from './party';

const LINES = 5;

/** A press on a button leaves the focus in the field. */
const keepFocus = (event: MouseEvent) => event.preventDefault();

interface ComposerProps {
  /** The key its words and its stand-ins are kept by. */
  chatKey: string;
  /** Where the chat it sends to stands. */
  home: ChatHome;
  /** Who answers. */
  party: Party;
  /** The party answers now. */
  answering: boolean;
  /** The use's send of a message: whether the server took it. */
  send: (message: string) => Promise<boolean>;
  /** The use's stop of the party's answer, and whether one is on its way. */
  stop: { act: () => Promise<void>; pending: boolean };
  /** A message of this browser's left for the server. */
  onSent: () => void;
  /** The server took a message of this browser's. */
  onTaken?: () => void;
  /** The field, which a use can put the focus in. */
  field: RefObject<HTMLTextAreaElement | null>;
  /** What the message opens with, its tag before the words, standing with its stand-in. */
  quote?: QuoteRef | null;
  /** The field takes no message. */
  disabled?: boolean;
  /** What stands over the field. */
  children?: ReactNode;
}

export function Composer({ chatKey, home, party, answering, send, stop, onSent, onTaken, field, quote = null, disabled = false, children }: ComposerProps) {
  const { text, change, leave } = useUnsentText(chatKey);
  const onWay = useSendOnWay(chatKey);
  const words = text.trim();
  const sendable = !disabled && !answering && onWay === undefined && words !== '';

  const sendIt = () => {
    field.current!.focus();
    if (!sendable) return;
    const message = quote === null ? words : `${quoteTag(quote)} ${words}`;
    const standIn = standInFor(chatKey, message, quote);
    const left = leave();
    onSent();
    void send(message).then((took) => {
      if (took) {
        left.taken();
        onTaken?.();
        standInTaken(standIn);
      } else {
        left.refused();
        standInRefused(standIn);
      }
    });
  };
  const stopIt = () => {
    field.current!.focus();
    void stop.act();
  };

  return (
    <ComposerBox
      home={home}
      party={party}
      field={field}
      text={text}
      onChange={change}
      onSend={sendIt}
      sendable={sendable}
      disabled={disabled}
      stop={answering ? { pending: stop.pending, onStop: stopIt } : null}
    >
      {children}
    </ComposerBox>
  );
}

interface ComposerBoxProps {
  home: ChatHome;
  /** Who answers, whom the field and Stop name. */
  party: Party;
  field: RefObject<HTMLTextAreaElement | null>;
  text: string;
  onChange: (text: string) => void;
  onSend: () => void;
  /** Send takes the words now. */
  sendable: boolean;
  /** The field waits: it takes no typing. */
  waiting?: boolean;
  /** The field takes no message. */
  disabled?: boolean;
  /** Stop in Send's place, while the party answers. */
  stop?: { pending: boolean; onStop: () => void } | null;
  /** What stands over the field. */
  children?: ReactNode;
}

/** The composer as it stands: the field and Send, or Stop in Send's place, what stands over the field above them. */
export function ComposerBox({ home, party, field, text, onChange, onSend, sendable, waiting = false, disabled = false, stop = null, children }: ComposerBoxProps) {
  return (
    <div className="composer" data-testid="chat.composer">
      {/* In the timeline's column as the transcript is, its glass the column's width. */}
      <div className={cn('composer-box', home === 'feed' ? 'mx-auto max-w-(--column) px-6 max-[900px]:px-3' : 'px-3.5')}>
        <div className="glass" aria-hidden="true" data-testid="chat.composer.glass">
          <i />
          <i />
          <i />
          <b />
        </div>
        {children}
        <div className="field-row">
          <TextField
            ref={field}
            value={text}
            onChange={onChange}
            onSend={onSend}
            label={party.field}
            placeholder={party.field}
            disabled={disabled}
            readOnly={waiting}
            lines={LINES}
            survivesReload
            testId="chat.composer.field"
          />
          {stop !== null ? (
            <button
              type="button"
              className="btn btn-soft btn-icon"
              disabled={stop.pending}
              onMouseDown={keepFocus}
              onClick={stop.onStop}
              title={party.stop}
              aria-label="Stop"
              data-testid="chat.composer.stop"
            >
              <Square className="size-3.5 fill-current" aria-hidden="true" />
            </button>
          ) : (
            <button
              type="button"
              className="btn btn-primary btn-icon"
              disabled={!sendable}
              onMouseDown={keepFocus}
              onClick={onSend}
              title="Send (Ctrl+Enter)"
              aria-label="Send"
              data-testid="chat.composer.send"
            >
              <SendHorizontal className="icon" aria-hidden="true" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
