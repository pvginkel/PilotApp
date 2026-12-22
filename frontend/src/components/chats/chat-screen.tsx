/**
 * The Chat screen (F175), a module of its own, which the shell loads as an address first names it:
 * off a phone Chat's list of chats at the left (`ChatList`, F178.1), the divider that sets its width
 * (`ListDivider`, F175.7), and the conversation's column. The column holds the chat its address
 * names, `#chat/<id>`, which a row of the list opens, its row selected (`ChatConversation`, F178.3,
 * F178.4), and at `#chat/new` a new chat's page. Off a phone `#chat/` alone, where Chat's tab in the
 * top bar enters, is the chat last open in this browser, else a new chat, the entry replaced by
 * that address (F175.2); on a phone it is Chat's list. The chat last open is the one this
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
 * it now, or Pilot's mark and "Pilot". An environment and a folder landing there ask Pilot's start
 * for a person of the environment, whatever its status, POST /api/environments/<env_id>/start,
 * which goes on in the background: the new chat waits on nothing of it and shows nothing of it,
 * and its first Send joins it or starts the environment again (F176.7, F183.1). The modal's pick
 * opens a new chat on it, at `#chat/new`, a new entry where a chat was open, the text typed for a
 * new chat before cleared. The pick and the model and effort picked live in the page alone until
 * the first Send makes the chat: a reload shows nothing picked. The modal closes on a pick, on its
 * cross, Esc, a press outside it or on New chat again, and as the screen goes out of sight; closed
 * but by a pick it changes nothing. A pick the page form completes while the modal stands, its
 * folders read, waits, asking no start: the later act wins, so a pick in the modal replaces it,
 * and the modal closed but by a pick lets it land as it would have with no modal open, its start
 * asked then. The first Send's chat takes the new chat's place in the history, `#chat/<id>`,
 * where the page still shows the new chat, the focus going on in its field. The open chat's
 * environment gone, the bar over its composer opens the picker on its repository's environments as
 * the modal over the column (F180.5; chat-conversation.tsx). One modal stands at a time, New
 * chat's or that one, which closes too as another chat opens.
 *
 * On a phone `#chat/` is Chat's list, a page of the home across the screen, its head "Chat" with
 * New chat and KubeCoder's icon, and the home's tab line at its foot (F178.1, F175.5). Chat sits
 * over the home as a project's tabs over its Timeline (F175.6): Chat's tab on the home pushes the
 * list's entry over the home's, and Projects' tab on the list is Back to it (`home-tabs.tsx`). A
 * Chat address opened cold has the home's entry put under it; one typed into a page already open
 * has none, so that Back from it shows the page that was open. A chat, a new chat, the picker and
 * the Environments popup are each a view over the list, an entry of its own over the list's, which
 * Back takes off, taking the whole screen with no tabs; the list lies under them out of sight,
 * keeping its scroll. A row's press pushes its chat's view, New chat the picker's view and
 * KubeCoder's icon the popup's screen, and the picker's pick puts the new chat's view in the
 * picker's place. A chat's view, or a new chat's, has a view's head (F178.3): the arrow back at its
 * left, a chat's status mark and its title on one line, and under them, inside the head and lined up
 * with the title, its second line, the head growing to its two lines; a new chat's has no mark, the
 * pick's line under "New chat". The arrow, and Esc (F98.5), show the list: Back where the view lies
 * on the list's entry, else the list in the view's place. A new chat with nothing picked has the
 * page form across the view under the head. The bar of a chat whose environment is gone stands over
 * the composer at the view's foot, its button opening the picker as a view of its own over the
 * chat's, an entry Back takes off, the chat lying under it out of sight, keeping its scroll
 * (F176.12).
 *
 * A window that crosses a phone's width keeps the screen as it was left, the chat open and a new
 * chat's pick and typed text, and takes Chat's layout with it (F175.6): the views of the pickers and
 * the popup come off as it leaves a phone's width, `#chat/` then a chat, and the modals and the
 * popup close as it comes to one.
 */

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useRouter, useRouterState, type HistoryState } from '@tanstack/react-router';
import { ArrowLeft } from 'lucide-react';
import { ChatConversation, ChatTitles } from '@/components/chats/chat-conversation';
import { ChatList } from '@/components/chats/chat-list';
import { NewChat } from '@/components/chats/new-chat';
import { EnvPicker, type Pick } from '@/components/environments/env-picker';
import { EnvPopup } from '@/components/environments/env-popup';
import { EnvWhere, PilotWhere } from '@/components/environments/env-where';
import { ListDivider } from '@/components/shared/list-divider';
import { HomeTabs } from '@/components/shell/home-tabs';
import { askFocus, NEW_CHAT } from '@/hooks/use-chat-acts';
import { useFleet } from '@/hooks/use-fleet';
import type { OpenChat } from '@/hooks/use-open-chat';
import { usePhone } from '@/hooks/use-phone';
import { putHomeUnder } from '@/hooks/use-phone-home';
import { ScreenInView } from '@/hooks/use-screens';
import { putUnsentText } from '@/hooks/use-unsent-text';
import { usePostEnvironmentsStartByEnvId } from '@/lib/api/generated/hooks';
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
    /** On a phone, the picker's view over the chat whose environment is gone. */
    gonePicker?: boolean;
    /** On a phone, the view's entry lies on Chat's list's, which Back shows. */
    overList?: boolean;
  }
}

/** The state of a view's entry pushed over Chat's list on a phone. */
const OVER_LIST: HistoryState = { overList: true };

/**
 * Whether the entry showing is the browser's own, an address typed into a page already open: the
 * browser holds no state for it, the app's entries and the one the page loaded at all holding one.
 */
const typedIn = (): boolean => window.history.state === null;

/** Off a phone the modal over the column: New chat's, or the picker of the chat whose environment is gone. */
type DeskModal = 'new' | { gone: string } | null;

/** Keeps the chat last open in this browser, by its id; none for a new chat's page. */
function rememberChat(lastChat: string | null): void {
  if (browserState().lastChat !== lastChat) rememberInBrowser({ lastChat });
}

export function ChatScreen({ shown }: { shown: boolean }) {
  const phone = usePhone();
  const router = useRouter();
  const place = useChatAddress(phone);
  const { over, open } = place;
  const pickers = usePickers(phone, shown, open);
  const { modal, goneView } = pickers;
  const envs = useEnvironmentsPopup(phone, shown);
  const { popup } = envs;
  const { picked, runsOn, setRunsOn, pickOnPage, pickInModal, made } = useNewChat(phone, open, modal, pickers.close);
  const views = { viewModal: pickers.viewModal, viewPopup: envs.viewPopup, viewGone: pickers.viewGone };
  useLastChat(place, views);
  const toList = usePhoneHistory(phone, shown, over, views);
  const chatHeld = useChatHeld(phone, toList);
  const [columns, setColumns] = useState<HTMLDivElement | null>(null);
  // Off a phone the column shows always.
  const viewing = !phone || over;
  // On a phone the list lies out of sight under every view.
  const under = phone && (over || modal || popup);

  // A row's press: its chat, a new entry, on a phone its view over the list.
  const openChat = (chatId: string) => router.history.push(chatHref(router.history.location.href, chatId), phone ? OVER_LIST : {});
  const picker = modal && <EnvPicker form="modal" pilot folders onPick={pickInModal} onClose={pickers.close} opener={pickers.opener} testId="chats.new.picker" />;

  return (
    <ScreenInView value={shown}>
      <section className={shown ? 'chats' : 'chats away'} inert={!shown} aria-label="Chat" data-testid="chats">
        <div ref={setColumns} className="cs">
          <div className={cn('cl-page', under && 'under')} inert={under}>
            <ChatList
              phone={phone}
              open={phone ? null : open}
              newChat={pickers.newChat}
              environments={envs.environments}
              picking={modal}
              popup={popup}
              onNewChat={pickers.openPicker}
              onEnvironments={envs.openPopup}
              onOpen={openChat}
            />
            {phone ? <HomeTabs shown="chat" /> : <ListDivider columns={columns} testId="chats.list.divider" />}
          </div>
          {viewing && (
            <main className={cn('cv', goneView && 'covered')} aria-label="The conversation" data-testid="chats.conversation">
              <ConversationHead phone={phone} open={open} picked={picked} covered={goneView} onBack={toList} />
              {open === null ? (
                <NewChat picked={picked} onPick={pickOnPage} runsOn={runsOn} onRunsOn={setRunsOn} onMade={made} />
              ) : (
                <ChatConversation key={open} chatId={open} picking={pickers.goneShown} onPicking={pickers.gonePicking} onHeld={chatHeld} />
              )}
              {!phone && picker}
            </main>
          )}
        </div>
        {phone && picker}
        {popup && <EnvPopup onClose={envs.closePopup} opener={envs.popupOpener} testId="chats.envs.popup" />}
      </section>
    </ScreenInView>
  );
}

/** What the Chat address showing opens. */
interface ChatPlace {
  /** The Chat address showing, none while another screen's shows. */
  address: string | undefined;
  /** Off a phone `#chat/` alone, which opens the chat last open, else a new chat. */
  bare: boolean;
  /**
   * On a phone whether a view lies over the list, at a chat's address or a new chat's, kept while
   * another screen's address shows.
   */
  over: boolean;
  /** The chat open, null for a new chat. */
  open: string | null;
}

/**
 * The Chat address showing and what it opens: the chat it names, kept while another screen's
 * address shows and on a phone's list.
 */
function useChatAddress(phone: boolean): ChatPlace {
  const address = useRouterState({
    select: (state) => {
      const hash = hashOf(state.location.href);
      return screenOf(hash) === 'chat' ? hash : undefined;
    },
  });
  const bare = address !== undefined && !phone && namesNoChat(address);
  const [over, setOver] = useState(address !== undefined && !namesNoChat(address));
  if (address !== undefined && over === namesNoChat(address)) setOver(!over);
  const named = address === undefined || (phone && namesNoChat(address)) ? undefined : bare ? browserState().lastChat : chatNamed(address);
  const [open, setOpen] = useState(named ?? null);
  if (named !== undefined && named !== open) setOpen(named);
  return { address, bare, over, open };
}

/** On a phone the entries of the views over Chat's page: the picker's, the Environments popup's, and the gone environment's picker's. */
interface ViewEntries {
  viewModal: boolean;
  viewPopup: boolean;
  viewGone: boolean;
}

/**
 * The two pickers: New chat's, and the one of the open chat whose environment is gone. Off a phone
 * each is the page's modal over the column, one at a time; on one each is its entry in the history,
 * a view, the gone environment's over its chat's.
 */
function usePickers(phone: boolean, shown: boolean, open: string | null) {
  const router = useRouter();
  const [deskModal, setDeskModal] = useState<DeskModal>(null);
  const viewModal = useRouterState({ select: (state) => state.location.state.envPicker === true });
  if (deskModal !== null && (!shown || phone || (deskModal !== 'new' && deskModal.gone !== open))) setDeskModal(null);
  const modal = phone ? viewModal : deskModal === 'new';
  // On a phone the picker of the chat whose environment is gone is a view over its chat's; closed,
  // it is gone at once, its entry taken off as the browser goes back.
  const viewGone = useRouterState({ select: (state) => state.location.state.gonePicker === true });
  const [goneClosing, setGoneClosing] = useState(false);
  if (goneClosing && !viewGone) setGoneClosing(false);
  const goneView = phone && viewGone && !goneClosing;
  const goneShown = phone ? goneView : deskModal !== null && deskModal !== 'new';
  const newChat = useRef<HTMLButtonElement>(null);

  const openPicker = () => {
    if (!phone) setDeskModal('new');
    else router.history.push(router.history.location.href, { ...router.history.location.state, envPicker: true });
  };
  const close = useCallback(() => {
    if (phone) router.history.back();
    else setDeskModal(null);
  }, [phone, router]);
  // The picker of the open chat whose environment is gone, opened or closed: off a phone the modal
  // over the column, on one its view over the chat's.
  const gonePicking = useCallback(
    (on: boolean) => {
      if (!phone) setDeskModal(on && open !== null ? { gone: open } : null);
      else if (on) router.history.push(router.history.location.href, { ...router.history.location.state, gonePicker: true });
      else {
        setGoneClosing(true);
        router.history.back();
      }
    },
    [phone, open, router],
  );
  const opener = useCallback((target: Element) => newChat.current!.contains(target), []);
  return { modal, viewModal, viewGone, goneView, goneShown, newChat, openPicker, close, gonePicking, opener };
}

/** The Environments popup: off a phone the page's, over the screen; on one its entry in the history, a view. */
function useEnvironmentsPopup(phone: boolean, shown: boolean) {
  const router = useRouter();
  const [deskPopup, setDeskPopup] = useState(false);
  const viewPopup = useRouterState({ select: (state) => state.location.state.envPopup === true });
  if (deskPopup && (!shown || phone)) setDeskPopup(false);
  const popup = phone ? viewPopup : deskPopup;
  const environments = useRef<HTMLButtonElement>(null);

  const openPopup = () => {
    if (!phone) setDeskPopup(true);
    else router.history.push(router.history.location.href, { ...router.history.location.state, envPopup: true });
  };
  const closePopup = useCallback(() => {
    if (phone) router.history.back();
    else setDeskPopup(false);
  }, [phone, router]);
  const popupOpener = useCallback((target: Element) => environments.current!.contains(target), []);
  return { popup, viewPopup, environments, openPopup, closePopup, popupOpener };
}

/**
 * A new chat up to its first Send: its pick, the pick the page form completed while New chat's
 * modal stood, and the model and effort picked; the page form's pick, the modal's, and the chat its
 * first Send made. An environment and a folder landing as the pick ask the environment's start.
 */
function useNewChat(phone: boolean, open: string | null, modal: boolean, closePicker: () => void) {
  const router = useRouter();
  const { mutate: start } = usePostEnvironmentsStartByEnvId();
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
    if (picked !== null && 'env' in picked) start({ path: { env_id: picked.env.env_id } });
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

/**
 * The chat last open in this browser: off a phone `#chat/` alone takes the address of what it
 * opens, in its place, and a new chat's page is the chat last open.
 */
function useLastChat({ address, bare, open }: ChatPlace, { viewModal, viewPopup }: ViewEntries) {
  const router = useRouter();
  // `#chat/` alone takes the address of what it opens, in its place, once a phone's view the window
  // crossed off its width is taken off it.
  useLayoutEffect(() => {
    if (!bare || viewModal || viewPopup) return;
    const { href, state } = router.history.location;
    if (namesNoChat(hashOf(href))) router.history.replace(open === null ? newChatHref(href) : chatHref(href, open), state);
  }, [bare, viewModal, viewPopup, open, router]);
  // A new chat's page is the chat last open, and a chat once Pilot is known to hold it (`useChatHeld`).
  const newChatShown = address !== undefined && !namesNoChat(address) && chatNamed(address) === null;
  useEffect(() => {
    if (newChatShown) rememberChat(null);
  }, [newChatShown]);
}

/**
 * Chat's history on a phone: the home put under an entry, a view's way back to the list, which it
 * gives, and Esc on a view; and a window that crosses off a phone's width taking the views' entries
 * off.
 */
function usePhoneHistory(phone: boolean, shown: boolean, over: boolean, { viewModal, viewPopup, viewGone }: ViewEntries) {
  const router = useRouter();
  // On a phone a view's arrow: the list, Back where the view lies on its entry.
  const toList = useCallback(() => {
    const { href, state } = router.history.location;
    if (state.overList === true) router.history.back();
    else router.history.replace(chatScreenHref(href), { overHome: state.overHome });
  }, [router]);
  // On a phone an entry Chat shows at that lies on no home's or list's has the home's put under it,
  // unless it is an address typed into the page.
  useLayoutEffect(() => {
    if (!phone || !shown) return;
    const { href, state } = router.history.location;
    if (state.overHome === true || state.overList === true || typedIn()) return;
    putHomeUnder(router.history, [{ href, state: { ...state, overHome: true } }]);
  }, [phone, shown, router]);
  // On a phone a chat's view, or a new chat's: Esc is its arrow (F98.5).
  useEscape('overlay', phone && shown && over, toList);
  // A window that crosses a phone's width takes the view's entry off.
  useEffect(() => {
    if (!phone && (viewModal || viewPopup || viewGone)) router.history.back();
  }, [phone, viewModal, viewPopup, viewGone, router]);
  return toList;
}

/**
 * The chat's read says whether Pilot holds it: a chat it holds is the chat last open; one it does
 * not hold is forgotten, its address reading as `#chat/`, on a phone the list (`toList`).
 */
function useChatHeld(phone: boolean, toList: () => void) {
  const router = useRouter();
  return useCallback(
    (chatId: string, isHeld: boolean) => {
      if (isHeld) {
        rememberChat(chatId);
        return;
      }
      if (browserState().lastChat === chatId) rememberChat(null);
      const { href, state } = router.history.location;
      const hash = hashOf(href);
      if (screenOf(hash) !== 'chat' || chatNamed(hash) !== chatId) return;
      if (phone) toList();
      else router.history.replace(chatScreenHref(href), state);
    },
    [phone, router, toList],
  );
}

interface ConversationHeadProps {
  phone: boolean;
  /** The chat open, null for a new chat. */
  open: string | null;
  /** A new chat's pick. */
  picked: Pick | null;
  /** Under the gone environment's picker's view, out of sight. */
  covered: boolean;
  onBack: () => void;
}

/**
 * The conversation's head: on a phone the arrow back; a new chat's "New chat" over the line a pick
 * puts under it, or the chat's titles.
 */
function ConversationHead({ phone, open, picked, covered, onBack }: ConversationHeadProps) {
  return (
    <header className="cv-head" inert={covered} data-testid="chats.head">
      {phone && (
        <button
          type="button"
          className="btn btn-ghost btn-icon cv-back"
          onClick={onBack}
          title="Back"
          aria-label="Back"
          data-testid="chats.back"
        >
          <ArrowLeft className="icon" aria-hidden="true" />
        </button>
      )}
      {open === null ? (
        <div className="cv-titles">
          <div className="cv-title-row">
            <h1 className="cv-title" data-testid="chats.title">
              New chat
            </h1>
          </div>
          {picked === null ? <div className="cv-line" data-testid="chats.line" /> : <PickLine picked={picked} />}
        </div>
      ) : (
        <ChatTitles chatId={open} marked={phone} />
      )}
    </header>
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
