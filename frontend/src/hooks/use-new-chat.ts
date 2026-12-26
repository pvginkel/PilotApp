/**
 * A new chat of Chat's up to its first Send, as the page alone holds it (chat-screen.tsx): its pick,
 * the pick the page form completed while New chat's modal stood, and the model and effort picked;
 * the page form's pick, the modal's, and the chat its first Send made, each with what it does to the
 * address. An environment and a folder landing as the pick ask the environment's start, `start`.
 */

import { useEffect, useState } from 'react';
import { useRouter } from '@tanstack/react-router';
import type { Pick } from '@/components/environments/env-picker';
import { askFocus, NEW_CHAT } from '@/hooks/use-chat-acts';
import { OVER_LIST } from '@/hooks/use-chat-screen';
import type { OpenChat } from '@/hooks/use-open-chat';
import { putUnsentText } from '@/hooks/use-unsent-text';
import { DEFAULTS, type RunsOnPick } from '@/lib/chat/runs-on';
import { chatHref, chatNamed, hashOf, newChatHref, screenOf } from '@/lib/screens';

interface NewChatUse {
  /** On a phone. */
  phone: boolean;
  /** The chat open, null for a new chat. */
  open: string | null;
  /** New chat's modal stands. */
  modal: boolean;
  /** Closes that modal. */
  closePicker: () => void;
  /** Asks the environment's start, as a pick of one lands: one function for good, since a new one would ask it again. */
  start: (environmentId: string) => void;
}

export function useNewChat({ phone, open, modal, closePicker, start }: NewChatUse) {
  const router = useRouter();
  const [picked, setPicked] = useState<Pick | null>(null);
  // A pick the page form completed while the modal stood, which lands once the modal is gone.
  const [held, setHeld] = useState<Pick | null>(null);
  const [runsOn, setRunsOn] = useState<RunsOnPick>(DEFAULTS);
  if (held !== null && !modal) {
    setHeld(null);
    setPicked(held);
  }
  // Each pick that lands, a held one as it lands and never one the modal's pick replaced.
  useEffect(() => {
    if (picked !== null && 'env' in picked) start(picked.env.env_id);
  }, [picked, start]);

  const pickOnPage = (chosen: Pick) => {
    if (modal) setHeld(chosen);
    else setPicked(chosen);
  };
  // A new chat on the modal's pick, at `#chat/new`: off a phone a new entry where a chat was open,
  // on one its view in the picker's view's place over the list.
  const pickInModal = (chosen: Pick) => {
    setHeld(null);
    setPicked(chosen);
    putUnsentText(NEW_CHAT, '');
    const { href } = router.history.location;
    if (phone) {
      router.history.replace(newChatHref(href), OVER_LIST);
      return;
    }
    closePicker();
    if (open !== null) router.history.push(newChatHref(href), {});
  };
  // The chat made in the new chat's entry, where the page still shows the new chat.
  const made = (chat: OpenChat) => {
    setPicked(null);
    setHeld(null);
    setRunsOn(DEFAULTS);
    const { href, state } = router.history.location;
    const hash = hashOf(href);
    if (screenOf(hash) !== 'chat' || chatNamed(hash) !== null) return;
    askFocus(chat.id);
    router.history.replace(chatHref(href, chat.id), { overHome: state.overHome, overList: state.overList });
  };
  return { picked, runsOn, setRunsOn, pickOnPage, pickInModal, made };
}
