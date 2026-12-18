/**
 * A new chat in the conversation's column, up to its first Send (F179): nothing behind it on the
 * server, its pick and its model and effort the page's alone (`chat-screen.tsx`), so that a reload
 * shows it with nothing picked, its typed text kept.
 *
 * With nothing picked (F179.2) the column holds the picker's page form, and the composer at its
 * foot stands disabled whole until a pick: the field taking no text and no focus, its `…` menu and
 * Send disabled, Send's tooltip "Pick an environment first". Picked, the column is empty, the
 * composer enabled, the focus in its field (F179.1). At its foot's left the `…` menu, Model and
 * Effort from the server's offer (F178.6; runs-on-menu.tsx), at its right what is picked.
 *
 * Send makes the chat (F179.3) on the pick, the model and the effort: the message stands at once at
 * the column's end (use-stand-ins.ts), its words out of the field, which takes the next meanwhile.
 * Made, the message stands on under the chat's key and what was typed since goes with it, so that
 * both show in the chat the page opens next. A Send the server refuses takes the message away and
 * puts its words back in the field, what was typed since under them, the refusal the query
 * client's toast; nothing is made, and the pick stays. The words are kept in the browser under
 * `chats/new` until the server takes them (F182.12).
 */

import { useEffect, useMemo, useRef } from 'react';
import { focusField } from '@/components/chat/chat-field';
import { ChatColumn } from '@/components/chat/chat-column';
import { ComposerBox } from '@/components/chat/composer';
import { CLAUDE, PILOT } from '@/components/chat/party';
import { chatPeople } from '@/components/chat/people';
import { StandIns } from '@/components/chat/person-message';
import { RunsOnMenu } from '@/components/chat/runs-on-menu';
import { EnvPicker, type Pick } from '@/components/environments/env-picker';
import { chatComposerKey, NEW_CHAT, useStartChat } from '@/hooks/use-chat-acts';
import type { OpenChat } from '@/hooks/use-open-chat';
import { usePerson } from '@/hooks/use-self';
import { standInFor, standInRefused, standInTaken, useSendOnWay, useStandIns } from '@/hooks/use-stand-ins';
import { putUnsentText, useUnsentText } from '@/hooks/use-unsent-text';
import { useGetStandaloneChatsOffer } from '@/lib/api/generated/hooks';
import { unsentText } from '@/lib/browser-state';
import { runsOnOf, type RunsOnPick } from '@/lib/chat/runs-on';

/** Send's tooltip while nothing is picked. */
const NOWHERE = 'Pick an environment first';

interface NewChatProps {
  /** What a pick chose; null while nothing is picked. */
  picked: Pick | null;
  /** The page form's pick. */
  onPick: (pick: Pick) => void;
  runsOn: RunsOnPick;
  onRunsOn: (runsOn: RunsOnPick) => void;
  /** The chat its first Send made. */
  onMade: (chat: OpenChat) => void;
}

export function NewChat({ picked, onPick, runsOn, onRunsOn, onMade }: NewChatProps) {
  const person = usePerson();
  const people = useMemo(() => chatPeople(person, []), [person]);
  const standIns = useStandIns(NEW_CHAT);
  return (
    <ChatColumn
      home="feed"
      covered={false}
      composer={<NewComposer picked={picked} runsOn={runsOn} onRunsOn={onRunsOn} onMade={onMade} />}
      testId="chats.chat"
    >
      {picked === null ? (
        <div className="cn">
          <EnvPicker form="page" pilot onPick={onPick} testId="chats.picker" />
        </div>
      ) : (
        <StandIns standIns={standIns} people={people} after={null} />
      )}
    </ChatColumn>
  );
}

type NewComposerProps = Omit<NewChatProps, 'onPick'>;

function NewComposer({ picked, runsOn, onRunsOn, onMade }: NewComposerProps) {
  const { text, change, leave } = useUnsentText(NEW_CHAT);
  const onWay = useSendOnWay(NEW_CHAT);
  const start = useStartChat();
  const offer = useGetStandaloneChatsOffer().data;
  const field = useRef<HTMLDivElement>(null);
  const words = text.trim();
  const sendable = picked !== null && onWay === undefined && words !== '';

  // Each pick, and a new chat drawn on one, puts the focus in the field.
  useEffect(() => {
    if (picked !== null) focusField(field.current!);
  }, [picked]);

  const send = () => {
    field.current!.focus();
    if (picked === null || !sendable) return;
    const standIn = standInFor(NEW_CHAT, words);
    const left = leave();
    const where = 'pilot' in picked ? { kind: 'pilot' as const } : { kind: 'environment' as const, environment_id: picked.env.env_id, cwd: picked.folder };
    void start.act({ ...where, words, ...runsOn }).then((chat) => {
      if (chat === null) {
        left.refused();
        standInRefused(standIn);
        return;
      }
      left.taken();
      const key = chatComposerKey(chat.id);
      standInTaken(standIn, key);
      const since = unsentText(NEW_CHAT) ?? '';
      putUnsentText(NEW_CHAT, '');
      if (since !== '') putUnsentText(key, since);
      onMade(chat);
    });
  };

  return (
    <ComposerBox
      home="feed"
      party={picked !== null && 'env' in picked ? CLAUDE : PILOT}
      runsOn={runsOnOf(offer, runsOn)}
      field={field}
      text={text}
      onChange={change}
      onSend={send}
      sendable={sendable}
      off={picked === null ? NOWHERE : undefined}
      menu={<RunsOnMenu offer={offer} picked={runsOn} onPick={onRunsOn} disabled={picked === null} />}
    />
  );
}
