/**
 * A chat whose environment is gone (F180.5; `goneEnvironment()`, use-open-chat.ts): KubeCoder no
 * longer has it, deleted from the popup or elsewhere; a stopped environment is not gone, and a
 * Pilot chat never is. The chat keeps its transcript, its row and head naming the environment it
 * ran in by its last name (F182.7).
 *
 * Over its composer stands a bar in a draft's Create's form (ready-box.tsx): at its start the
 * primary button "Pick an environment" with the server icon, then the line "<name>, this chat's
 * environment, is gone.". The composer is disabled meanwhile, as a new chat's before its pick
 * (F179.2); on a phone the bar stands over the composer at the view's foot. The button opens the
 * picker as the modal over the conversation's column (F176.10), on a phone as a view of its own over
 * the chat's (F176.12), which a pick closes before the chat is bound: the chat's repository's
 * environments alone, yours of it and the managed ones of it behind the swap row, with no Pilot row
 * and no folder screen, a pick the environment alone, taken at once whether it runs or not, with no
 * start. The pick binds the chat to that environment in its own folder, for everyone
 * (use-chat-acts.ts), and the composer takes the focus once it is bound; the next message resumes
 * the conversation there, starting the environment where it is stopped. Where it has no such
 * folder, that message's turn fails with KubeCoder's reason and the server binds the chat back, its
 * bar asking again.
 */

import type { RefObject } from 'react';
import { Server } from 'lucide-react';
import { EnvPicker, type EnvPick } from '@/components/environments/env-picker';
import { ReadyBox } from '@/components/shared/ready-box';
import { useBindChat } from '@/hooks/use-chat-acts';
import type { ChatEnvironment } from '@/hooks/use-open-chat';

interface GoneBarProps {
  environment: ChatEnvironment;
  /** The picker it opens stands. */
  picking: boolean;
  onPick: () => void;
  button: RefObject<HTMLButtonElement | null>;
}

/** The bar over the composer of a chat whose environment is gone. */
export function GoneBar({ environment, picking, onPick, button }: GoneBarProps) {
  return (
    <ReadyBox className="mx-auto mb-2.5 w-fit bg-background" testId="chats.gone">
      <button
        ref={button}
        type="button"
        className="btn btn-primary btn-sm"
        onClick={onPick}
        aria-haspopup="dialog"
        aria-expanded={picking}
        data-testid="chats.gone.pick"
      >
        <Server className="icon" aria-hidden="true" />
        Pick an environment
      </button>
      <span data-testid="chats.gone.line">{environment.name}, this chat's environment, is gone.</span>
    </ReadyBox>
  );
}

interface GonePickerProps {
  chatId: string;
  environment: ChatEnvironment;
  onClose: () => void;
  /** What opened it, pressed again: its click closes it. */
  opener: (target: Element) => boolean;
}

/** The picker on the chat's repository's environments, whose pick binds the chat. */
export function GonePicker({ chatId, environment, onClose, opener }: GonePickerProps) {
  const bind = useBindChat(chatId);
  const pick = ({ env }: EnvPick) => {
    onClose();
    void bind.act(env.env_id);
  };
  return (
    <EnvPicker
      form="modal"
      pilot={false}
      folders={false}
      // A chat's environment was reported before the chat was made, its repository with it.
      repo={environment.repo!}
      onPick={pick}
      onClose={onClose}
      opener={opener}
      testId="chats.gone.picker"
    />
  );
}
