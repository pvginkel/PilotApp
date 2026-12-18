/**
 * The Chat screen (F175), a module of its own, which the shell loads as an address first names it:
 * off a phone Chat's list of chats at the left (`ChatList`, F178.1), the divider that sets its width
 * (`ListDivider`, F175.7), and the conversation's column. The column holds the chat its address
 * names, `#chat/<id>`, which a row of the list opens, its row selected (`ChatConversation`, F178.3,
 * F178.4), and at `#chat/new` a new chat's page. Off a phone `#chat/` alone, where Chat's tab in the
 * top bar enters, is the chat last open in this browser, else a new chat, the entry replaced by
 * that address (F175.2); on a phone it is a new chat's page. The chat last open is the one this
 * screen last showed, a new chat's page among them, kept in the browser once Pilot is known to hold
 * it. An address naming a chat Pilot does not hold reads as `#chat/`, its entry replaced, with no
 * message. The chat open stays while another screen's address shows, and out of sight the screen
 * lies under the one that shows, its visibility off and inert, never rebuilt, so that it is found as
 * it was left (F175.3), and what lies under it is out of view (`ScreenInView`).
 *
 * A new chat's page has its head on the side's tint, "New chat" over the line a pick puts under it,
 * which keeps its height while nothing is picked (F179.2). New chat, in the list's head, opens the
 * picker as a modal over the conversation column, its Pilot row first (F179.1), a chat open or not,
 * and beside it KubeCoder's icon opens the Environments popup over the screen, pressed while the
 * popup is open, a press again closing it (F177.1); the popup closes as the screen goes out of
 * sight. Under the head the column holds the picker's page form, centred both ways, 90 % of the
 * column's text width and 560 px high, until a pick takes it away (F176.1), and the new chat's
 * composer at its foot (`NewChat`). A pick on either form puts what it chose on the line: the
 * environment and the folder in their one form (F176.14), the environment's name as the fleet has
 * it now, or Pilot's mark and "Pilot". The modal's pick opens a new chat on it, at `#chat/new`, a
 * new entry where a chat was open, the text typed for a new chat before cleared. The pick and the
 * model and effort picked live in the page alone until the first Send makes the chat: a reload
 * shows nothing picked. The modal closes on a pick, on its cross, Esc, a press outside it or on New
 * chat again, and as the screen goes out of sight; closed but by a pick it changes nothing. A pick
 * the page form completes while the modal stands, its folders read, waits: the later act wins, so a
 * pick in the modal replaces it, and the modal closed but by a pick lets it land as it would have
 * with no modal open. The first Send's chat takes the new chat's place in the history, `#chat/<id>`,
 * where the page still shows the new chat, the focus going on in its field. The open chat's
 * environment gone, the bar over its composer opens the picker on its repository's environments as
 * the modal over the column (F180.5; chat-conversation.tsx). One modal stands at a time, New
 * chat's or that one, which closes too as another chat opens.
 *
 * On a phone it is a new chat's view over the home (F175.6, F176.12), with no list: its entry lies
 * on the home's, put under it where it does not, its head a view's, the arrow back at its left,
 * New chat and KubeCoder's icon at its right end, Esc Back as it is (F98.5), the pick's line
 * inside it under "New chat"; the page form
 * stands across the view under the head. The modal and the popup are each a view of its own, an
 * entry in the browser's history over the page's, which its arrow, Esc and Back take off, and a
 * window that crosses a phone's width closes it. The modal's pick where a chat is open puts the new
 * chat in the view's entry.
 */

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useRouter, useRouterState } from '@tanstack/react-router';
import { ArrowLeft, MessageSquarePlus } from 'lucide-react';
import { ChatConversation, ChatTitles } from '@/components/chats/chat-conversation';
import { ChatList } from '@/components/chats/chat-list';
import { ListDivider } from '@/components/chats/list-divider';
import { NewChat } from '@/components/chats/new-chat';
import { KubeCoderIcon } from '@/components/environments/env-icons';
import { EnvPicker, type Pick } from '@/components/environments/env-picker';
import { EnvPopup } from '@/components/environments/env-popup';
import { EnvWhere, PilotWhere } from '@/components/environments/env-where';
import { askFocus, NEW_CHAT } from '@/hooks/use-chat-acts';
import { useFleet } from '@/hooks/use-fleet';
import type { OpenChat } from '@/hooks/use-open-chat';
import { usePhone } from '@/hooks/use-phone';
import { putHomeUnder } from '@/hooks/use-phone-home';
import { ScreenInView } from '@/hooks/use-screens';
import { putUnsentText } from '@/hooks/use-unsent-text';
import { browserState, rememberInBrowser } from '@/lib/browser-state';
import { DEFAULTS, type RunsOnPick } from '@/lib/chat/runs-on';
import { whereText } from '@/lib/fleet';
import { useEscape } from '@/lib/keys';
import { chatHref, chatNamed, chatScreenHref, hashOf, namesNoChat, newChatHref, screenOf } from '@/lib/screens';
import { cn } from '@/lib/utils';
import './chats.css';

declare module '@tanstack/react-router' {
  interface HistoryState {
    /** On a phone, the picker's view over the page. */
    envPicker?: boolean;
    /** On a phone, the Environments popup's view over the page. */
    envPopup?: boolean;
  }
}

/** Off a phone the modal over the column: New chat's, or the picker of the chat whose environment is gone. */
type DeskModal = 'new' | { gone: string } | null;

/** Keeps the chat last open in this browser, by its id; none for a new chat's page. */
function rememberChat(lastChat: string | null): void {
  if (browserState().lastChat !== lastChat) rememberInBrowser({ lastChat });
}

export function ChatScreen({ shown }: { shown: boolean }) {
  const phone = usePhone();
  const router = useRouter();
  // The Chat address showing, none while another screen's shows.
  const address = useRouterState({
    select: (state) => {
      const hash = hashOf(state.location.href);
      return screenOf(hash) === 'chat' ? hash : undefined;
    },
  });
  // Off a phone `#chat/` alone opens the chat last open, else a new chat.
  const bare = address !== undefined && !phone && namesNoChat(address);
  // The chat a Chat address names, kept while another screen's address shows.
  const named = address === undefined ? undefined : bare ? browserState().lastChat : chatNamed(address);
  const [open, setOpen] = useState(named ?? null);
  if (named !== undefined && named !== open) setOpen(named);
  const [picked, setPicked] = useState<Pick | null>(null);
  // A pick the page form completed while the modal stood, which lands once the modal is gone.
  const [held, setHeld] = useState<Pick | null>(null);
  const [runsOn, setRunsOn] = useState<RunsOnPick>(DEFAULTS);
  // Off a phone the modal and the popup are the page's; on one, each its entry in the history. The
  // modal off a phone is New chat's, or the picker of the chat open whose environment is gone.
  const [deskModal, setDeskModal] = useState<DeskModal>(null);
  const viewModal = useRouterState({ select: (state) => state.location.state.envPicker === true });
  if (deskModal !== null && (!shown || phone || (deskModal !== 'new' && deskModal.gone !== open))) setDeskModal(null);
  const modal = phone ? viewModal : deskModal === 'new';
  if (held !== null && !modal) {
    setHeld(null);
    setPicked(held);
  }
  const newChat = useRef<HTMLButtonElement>(null);
  const [deskPopup, setDeskPopup] = useState(false);
  const viewPopup = useRouterState({ select: (state) => state.location.state.envPopup === true });
  if (deskPopup && (!shown || phone)) setDeskPopup(false);
  const popup = phone ? viewPopup : deskPopup;
  const environments = useRef<HTMLButtonElement>(null);
  const [columns, setColumns] = useState<HTMLDivElement | null>(null);

  // `#chat/` alone takes the address of what it opens, in its place.
  useLayoutEffect(() => {
    if (!bare) return;
    const { href, state } = router.history.location;
    if (namesNoChat(hashOf(href))) router.history.replace(open === null ? newChatHref(href) : chatHref(href, open), state);
  }, [bare, open, router]);
  // A new chat's page is the chat last open, and a chat once Pilot is known to hold it (`chatHeld`).
  const newChatShown = address !== undefined && !namesNoChat(address) && chatNamed(address) === null;
  useEffect(() => {
    if (newChatShown) rememberChat(null);
  }, [newChatShown]);
  // The chat's read says whether Pilot holds it: a chat it does not hold is forgotten, its address
  // reading as `#chat/`.
  const chatHeld = useCallback(
    (chatId: string, isHeld: boolean) => {
      if (isHeld) {
        rememberChat(chatId);
        return;
      }
      if (browserState().lastChat === chatId) rememberChat(null);
      const { href, state } = router.history.location;
      const hash = hashOf(href);
      if (screenOf(hash) === 'chat' && chatNamed(hash) === chatId) router.history.replace(chatScreenHref(href), state);
    },
    [router],
  );

  useLayoutEffect(() => {
    if (!phone || !shown) return;
    const { href, state } = router.history.location;
    if (state.overHome !== true) putHomeUnder(router.history, [{ href, state: { ...state, overHome: true } }]);
  }, [phone, shown, router]);
  // On a phone the page is a view: Esc is Back from it (F98.5), as its arrow is.
  useEscape('overlay', phone && shown, () => router.history.back());
  // A window that crosses a phone's width takes the view's entry off.
  useEffect(() => {
    if (!phone && (viewModal || viewPopup)) router.history.back();
  }, [phone, viewModal, viewPopup, router]);

  const openPicker = () => {
    if (!phone) setDeskModal('new');
    else router.history.push(router.history.location.href, { ...router.history.location.state, envPicker: true });
  };
  const close = useCallback(() => {
    if (phone) router.history.back();
    else setDeskModal(null);
  }, [phone, router]);
  // The picker of the chat whose environment is gone, opened or closed.
  const goneModal = useCallback((chatId: string, on: boolean) => setDeskModal(on ? { gone: chatId } : null), []);
  const opener = useCallback((target: Element) => newChat.current!.contains(target), []);
  const openPopup = () => {
    if (!phone) setDeskPopup(true);
    else router.history.push(router.history.location.href, { ...router.history.location.state, envPopup: true });
  };
  const closePopup = useCallback(() => {
    if (phone) router.history.back();
    else setDeskPopup(false);
  }, [phone, router]);
  const popupOpener = useCallback((target: Element) => environments.current!.contains(target), []);
  const pickOnPage = (chosen: Pick) => {
    if (modal) setHeld(chosen);
    else setPicked(chosen);
  };
  // A new chat on the modal's pick, at `#chat/new`: a new entry where a chat was open, which on a
  // phone takes the view's.
  const pickInModal = (chosen: Pick) => {
    setHeld(null);
    setPicked(chosen);
    putUnsentText(NEW_CHAT, '');
    const { href, state } = router.history.location;
    if (!phone) {
      setDeskModal(null);
      if (open !== null) router.history.push(newChatHref(href), {});
    } else if (open === null) router.history.back();
    else router.history.replace(newChatHref(href), { ...state, envPicker: false });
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
    router.history.replace(chatHref(href, chat.id), { overHome: state.overHome });
  };

  return (
    <ScreenInView value={shown}>
      <section className={shown ? 'chats' : 'chats away'} inert={!shown} aria-label="Chat" data-testid="chats">
        <div ref={setColumns} className="cs">
          {!phone && (
            <>
              <ChatList
                open={open}
                newChat={newChat}
                environments={environments}
                picking={modal}
                popup={popup}
                onNewChat={openPicker}
                onEnvironments={openPopup}
              />
              <ListDivider columns={columns} />
            </>
          )}
          <main className="cv" aria-label="The conversation" data-testid="chats.conversation">
            <header className="cv-head" data-testid="chats.head">
              {phone && (
                <button
                  type="button"
                  className="btn btn-ghost btn-icon cv-back"
                  onClick={() => router.history.back()}
                  title="Back"
                  aria-label="Back"
                  data-testid="chats.back"
                >
                  <ArrowLeft className="icon" aria-hidden="true" />
                </button>
              )}
              {open === null ? (
                <div className="cv-titles">
                  <h1 className="cv-title" data-testid="chats.title">
                    New chat
                  </h1>
                  {picked === null ? <div className="cv-line" data-testid="chats.line" /> : <PickLine picked={picked} />}
                </div>
              ) : (
                <ChatTitles chatId={open} />
              )}
              {phone && (
                <>
                  <button
                    ref={newChat}
                    type="button"
                    className="btn btn-ghost btn-icon cv-new"
                    onClick={openPicker}
                    title="New chat"
                    aria-label="New chat"
                    aria-haspopup="dialog"
                    aria-expanded={modal}
                    data-testid="chats.new"
                  >
                    <MessageSquarePlus className="icon" aria-hidden="true" />
                  </button>
                  <button
                    ref={environments}
                    type="button"
                    className={cn('btn btn-ghost btn-icon ek-open', popup && 'on')}
                    onClick={openPopup}
                    title="Environments"
                    aria-label="Environments"
                    aria-haspopup="dialog"
                    aria-expanded={popup}
                    data-testid="chats.envs"
                  >
                    <KubeCoderIcon />
                  </button>
                </>
              )}
            </header>
            {open === null ? (
              <NewChat picked={picked} onPick={pickOnPage} runsOn={runsOn} onRunsOn={setRunsOn} onMade={made} />
            ) : (
              <ChatConversation
                key={open}
                chatId={open}
                picking={deskModal !== null && deskModal !== 'new'}
                onPicking={(on) => goneModal(open, on)}
                onHeld={chatHeld}
              />
            )}
            {modal && <EnvPicker form="modal" pilot folders onPick={pickInModal} onClose={close} opener={opener} testId="chats.new.picker" />}
          </main>
        </div>
        {popup && <EnvPopup onClose={closePopup} opener={popupOpener} testId="chats.envs.popup" />}
      </section>
    </ScreenInView>
  );
}

/** The line under "New chat" once a pick put something there, the environment's name followed live. */
function PickLine({ picked }: { picked: Pick }) {
  const fleet = useFleet();
  if ('pilot' in picked) {
    return (
      <div className="cv-line" title="Pilot" data-testid="chats.line">
        <PilotWhere testId="chats.line" />
      </div>
    );
  }
  const env = fleet?.environments.find((environment) => environment.env_id === picked.env.env_id) ?? picked.env;
  return (
    <div className="cv-line" title={whereText(env, picked.folder)} data-testid="chats.line">
      <EnvWhere env={env} folder={picked.folder} testId="chats.line" />
    </div>
  );
}
