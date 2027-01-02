/**
 * A session's composer (F44; the chat mockup's decision 7; design 7 decision 6): its box, the field
 * over a foot inside one border (F44.2). The field grows (F115), to five lines, Enter breaking the
 * line and Ctrl+Enter (Cmd+Enter) sending (F110), or the other way round by the person's pick for
 * the use's kind of chat (D508), the key that sends in Send's tooltip, and holds its words and a chip
 * per thing of Pilot's it names (chat-field.tsx, F44.1); while it is empty, "At your service" and
 * Pilot's mark in salute stand in its placeholder's place, whoever answers. At the foot's right stand the model and
 * effort the chat runs on, then Send, disabled while the field is empty and while a message is on
 * its way. Send writes each chip as the thing's full link in the words (F39.3), and takes
 * the words out of the field at once, to stand at the chat's end as the message (use-stand-ins.ts);
 * the field takes the next message meanwhile. A send the server refuses puts them back, what was
 * typed since under the words. While the party answers, Send's place is Stop, whoever sent the
 * message, ending the turn where it is; the field does not wait. The focus stays in the field after
 * Send and after Stop. Its words are kept in the browser until the server takes them (F133, D171).
 * Its use gives the key its words and its stand-ins are kept by, the send and the stop, the model
 * and effort, and the party, whom the field and Stop name. It lies over the chat's foot with no
 * divider, the chat scrolling under its frosted glass (mockup M3; `ChatColumn`, panel.css).
 *
 * Its box takes a use's menu at the foot's left (F184.6), and stands disabled whole where its use
 * has nowhere to send to (F179.2): the field taking no text and no focus, the menu and Send
 * disabled, Send's tooltip saying why, the box on the muted tint, its hint and the model and effort
 * faded.
 */

import type { MouseEvent, ReactNode, RefObject } from 'react';
import { SendHorizontal, Square } from 'lucide-react';
import { PilotIcon } from '@/components/shared/pilot-icon';
import { useEnterSends, type EnterSetting } from '@/hooks/use-enter-sends';
import { standInFor, standInRefused, standInTaken, useSendOnWay } from '@/hooks/use-stand-ins';
import { useUnsentText } from '@/hooks/use-unsent-text';
import { runsOnName, type RunsOn } from '@/lib/chat/runs-on';
import { cn } from '@/lib/utils';
import type { ChatHome } from './chat-empty-state';
import { ChatField, focusField } from './chat-field';
import type { Party } from './party';
import { ReadChip } from './read-chip';

/** The field's placeholder, drawn with Pilot's salute over the empty field, whoever answers. */
const HINT = 'At your service';

/** Send's tooltip in Chat while its box has nowhere to send to: a new chat before its pick, a chat whose environment is gone before another is picked (F179.2, F180.5). */
export const NOWHERE = 'Pick an environment first';

/** A press on a button leaves the focus in the field. */
const keepFocus = (event: MouseEvent) => event.preventDefault();

interface ComposerProps {
  /** The key its words and its stand-ins are kept by. */
  chatKey: string;
  /** Where the chat it sends to stands. */
  home: ChatHome;
  /** Who answers. */
  party: Party;
  /** What the chat runs on; undefined until read. */
  runsOn: RunsOn | undefined;
  /** The party answers now. */
  answering: boolean;
  /** The use's send of a message: whether the server took it. */
  send: (message: string) => Promise<boolean>;
  /** The use's stop of the party's answer, and whether one is on its way. */
  stop: { act: () => Promise<void>; pending: boolean };
  /** A message of this browser's left for the server. */
  onSent: () => void;
  /** The field, which a use can put the focus in. */
  field: RefObject<HTMLDivElement | null>;
  /** The field takes no message. */
  disabled?: boolean;
  /** Which of the person's two picks says whether Enter sends. */
  enter: EnterSetting;
  /** Nowhere to send to: the box disabled whole, Send's tooltip these words. */
  off?: string;
  /** What stands over the field. */
  children?: ReactNode;
}

export function Composer({ chatKey, home, party, runsOn, answering, send, stop, onSent, field, disabled = false, enter, off, children }: ComposerProps) {
  const { text, change, leave } = useUnsentText(chatKey);
  const onWay = useSendOnWay(chatKey);
  const words = text.trim();
  const sendable = !disabled && off === undefined && !answering && onWay === undefined && words !== '';

  const sendIt = () => {
    field.current!.focus();
    if (!sendable) return;
    const standIn = standInFor(chatKey, words);
    const left = leave();
    onSent();
    void send(words).then((took) => {
      if (took) {
        left.taken();
        standInTaken(standIn);
      } else {
        left.refused();
        standInRefused(standIn);
      }
    });
  };
  const stopIt = () => {
    focusField(field.current!);
    void stop.act();
  };

  return (
    <ComposerBox
      home={home}
      party={party}
      runsOn={runsOn}
      field={field}
      text={text}
      onChange={change}
      onSend={sendIt}
      sendable={sendable}
      disabled={disabled}
      stop={answering ? { pending: stop.pending, onStop: stopIt } : null}
      enter={enter}
      off={off}
    >
      {children}
    </ComposerBox>
  );
}

interface ComposerBoxProps {
  home: ChatHome;
  /** Who answers, whom the field and Stop name. */
  party: Party;
  /** What the chat runs on, at the foot's right; undefined until read. */
  runsOn: RunsOn | undefined;
  field: RefObject<HTMLDivElement | null>;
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
  /** Which of the person's two picks says whether Enter sends. */
  enter: EnterSetting;
  /** Nowhere to send to: the box disabled whole, Send's tooltip these words. */
  off?: string;
  /** The use's menu, at the foot's left, which its use disables with the box. */
  menu?: ReactNode;
  /** What stands over the field. */
  children?: ReactNode;
}

/** The composer as it stands: its box, the field over the foot, at the foot's right the model and effort and Send, or Stop in Send's place; what stands over the field above the box. */
export function ComposerBox({
  home,
  party,
  runsOn,
  field,
  text,
  onChange,
  onSend,
  sendable,
  waiting = false,
  disabled = false,
  stop = null,
  enter,
  off,
  menu,
  children,
}: ComposerBoxProps) {
  const nowhere = off !== undefined;
  const enterSends = useEnterSends(enter);
  return (
    <div className="composer" data-testid="chat.composer">
      {/* In the timeline's column as the transcript is, its glass the column's width. */}
      <div className={cn('composer-column', home === 'feed' ? 'mx-auto max-w-(--column) px-6 phone:px-3' : 'px-3.5')}>
        <div className="glass" aria-hidden="true" data-testid="chat.composer.glass">
          <i />
          <i />
          <i />
          <b />
        </div>
        {children}
        <div className={cn('composer-box', nowhere && 'off')} aria-disabled={nowhere || undefined} data-testid="chat.composer.box">
          <ChatField
            ref={field}
            value={text}
            onChange={onChange}
            onSend={onSend}
            enterSends={enterSends}
            label={party.field}
            placeholder={HINT}
            disabled={disabled || nowhere}
            readOnly={waiting}
            chip={ReadChip}
            testId="chat.composer.field"
          />
          <div className="composer-hint" aria-hidden="true" data-testid="chat.composer.hint">
            {HINT} <PilotIcon salute />
          </div>
          <div className="composer-foot" data-testid="chat.composer.foot">
            {menu}
            <span
              className="composer-run"
              title={runsOn === undefined ? undefined : 'The model and effort of your next message'}
              data-testid="chat.composer.runs-on"
            >
              {runsOn === undefined ? null : runsOnName(runsOn)}
            </span>
            {stop !== null ? (
              <button
                type="button"
                className="btn btn-soft btn-icon composer-btn stop"
                disabled={stop.pending}
                onMouseDown={keepFocus}
                onClick={stop.onStop}
                title={party.stop}
                aria-label="Stop"
                data-testid="chat.composer.stop"
              >
                <Square className="icon" aria-hidden="true" />
              </button>
            ) : (
              <button
                type="button"
                className="btn btn-primary btn-icon composer-btn"
                disabled={!sendable || nowhere}
                onMouseDown={keepFocus}
                onClick={onSend}
                title={off ?? `Send (${enterSends ? 'Enter' : 'Ctrl+Enter'})`}
                aria-label="Send"
                data-testid="chat.composer.send"
              >
                <SendHorizontal className="icon" aria-hidden="true" />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
