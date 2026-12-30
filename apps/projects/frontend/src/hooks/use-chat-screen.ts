/**
 * Which part of Chat's screen shows (chat-screen.tsx), by the router alone: what its address opens
 * (`useChatAddress`), its two pickers and the Environments popup, each a modal or a popup of the
 * page off a phone and an entry of its own in the history on one (`usePickers`,
 * `useEnvironmentsPopup`), the chat last open in this browser (`useLastChat`, `useChatHeld`), and
 * its history on a phone (`usePhoneHistory`). `phone` is whether the page is a phone's, and `shown`
 * whether Chat's is the screen that shows. The rules are the screen's, in its own head.
 */

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useRouter, useRouterState, type HistoryState } from '@tanstack/react-router';
import { LAYERS, useEscape } from 'pilot-ui';
import { putHomeUnder } from '@/hooks/use-phone-home';
import { browserState, rememberInBrowser } from '@/lib/browser-state';
import { chatHref, chatNamed, chatScreenHref, hashOf, namesNoChat, newChatHref, screenOf } from '@/lib/screens';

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
export const OVER_LIST: HistoryState = { overList: true };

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
export function useChatAddress(phone: boolean): ChatPlace {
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
export function usePickers(phone: boolean, shown: boolean, open: string | null) {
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
export function useEnvironmentsPopup(phone: boolean, shown: boolean) {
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
 * The chat last open in this browser: off a phone `#chat/` alone takes the address of what it
 * opens, in its place, and a new chat's page is the chat last open.
 */
export function useLastChat({ address, bare, open }: ChatPlace, { viewModal, viewPopup }: ViewEntries) {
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
export function usePhoneHistory(phone: boolean, shown: boolean, over: boolean, { viewModal, viewPopup, viewGone }: ViewEntries) {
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
  useEscape(LAYERS.sheet, phone && shown && over, toList);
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
export function useChatHeld(phone: boolean, toList: () => void) {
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
