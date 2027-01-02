/**
 * The Chat screen (F175), a module of its own, which the shell loads as an address first names it:
 * off a phone Chat's list of chats at the left (`ChatList`, F178.1), the divider that sets its width
 * (`ListDivider`, F175.7), and the conversation's column. The column holds the chat its address
 * names, `#chat/<id>`, which a row of the list opens, its row selected (`ChatConversation`, F178.3,
 * F178.4), and at `#chat/new` a new chat's page. Off a phone `#chat/` alone, where Chat's entry in the
 * navigation leads, is the chat last open in this browser, else a new chat, the entry replaced by
 * that address (F175.2); on a phone it is Chat's list. The chat last open is the one this
 * screen last showed, a new chat's page among them, kept in the browser once Pilot is known to hold
 * it. An address naming a chat Pilot does not hold reads as `#chat/`, its entry replaced, with no
 * message. The chat open stays while another screen's address shows, and out of sight the screen
 * lies under the one that shows, its visibility off and inert, never rebuilt, so that it is found as
 * it was left (F175.3), and what lies under it is out of view (`InView`). In a frame that the shell
 * hides it is out of sight too: it stays as it is laid out, and what is open over it closes.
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
 * for a person of the environment, whatever its status, POST
 * /api/projects/ui/environments/<env_id>/start, which goes on in the background: the new chat waits
 * on nothing of it and shows nothing of it, and its first Send joins it or starts the environment
 * again (F176.7, F183.1). The modal's pick opens a new chat on it, at `#chat/new`, a new entry
 * where a chat was open, the text typed for a new chat before cleared. The pick and the model and
 * effort picked live in the page alone until the first Send makes the chat: a reload shows nothing
 * picked. The modal closes on a pick, on its cross, Esc, a press outside it or on New chat again,
 * and as the screen goes out of sight; closed but by a pick it changes nothing. A pick the page
 * form completes while the modal stands, its folders read, waits, asking no start: the later act
 * wins, so a pick in the modal replaces it, and the modal closed but by a pick lets it land as it
 * would have with no modal open, its start asked then. The first Send's chat takes the new chat's
 * place in the history, `#chat/<id>`, where the page still shows the new chat, the focus going on
 * in its field. The open chat's environment gone, the bar over its composer opens the picker on its
 * repository's environments as the modal over the column (F180.5; chat-conversation.tsx). One modal
 * stands at a time, New chat's or that one, which closes too as another chat opens.
 *
 * On a phone `#chat/` is Chat's list, a page of the home across the screen, its head "Chat" with
 * New chat and KubeCoder's icon, and the shell's navigation at its foot (F178.1, F175.5;
 * `use-shell-parts.ts`). Chat sits over the home as a project's tabs over its Timeline (F175.6):
 * Chat's entry there pushes the list's entry over the home's in the history, and Projects' on the list
 * is Back to it (`use-entry-presses.ts`). A Chat address opened cold has the home's entry put under it; one typed into a page already open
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
 *
 * What shows by the address, and the entries of a phone's views, are `use-chat-screen.ts`'s, and
 * what a new chat holds up to its first Send `use-new-chat.ts`'s.
 */

import { useCallback, type ReactNode } from 'react';
import { useRouter } from '@tanstack/react-router';
import { ArrowLeft } from 'lucide-react';
import { usePhone } from 'pilot-ui';
import { ChatConversation, ChatTitles } from '@/components/chats/chat-conversation';
import { ChatList } from '@/components/chats/chat-list';
import { ChatsFrame } from '@/components/chats/chats-frame';
import { NewChat } from '@/components/chats/new-chat';
import { EnvPicker, type Pick } from '@/components/environments/env-picker';
import { EnvPopup } from '@/components/environments/env-popup';
import { EnvWhere, PilotWhere } from '@/components/environments/env-where';
import {
  OVER_LIST,
  useChatAddress,
  useChatHeld,
  useEnvironmentsPopup,
  useLastChat,
  usePhoneHistory,
  usePickers,
} from '@/hooks/use-chat-screen';
import { useFleet } from '@/hooks/use-fleet';
import { useNewChat } from '@/hooks/use-new-chat';
import { useShellParts } from '@/hooks/use-shell-parts';
import { usePostEnvironmentsStartByEnvId } from '@/lib/api/generated/hooks';
import { whereText, type Fleet } from '@/lib/fleet';
import { chatHref } from '@/lib/screens';
import './chats.css';

interface ChatScreenProps {
  /** Chat is the screen that the address names. */
  shown: boolean;
  /** It is, in a frame that the shell shows. */
  inView: boolean;
}

export function ChatScreen({ shown, inView }: ChatScreenProps) {
  const phone = usePhone();
  const router = useRouter();
  const place = useChatAddress(phone);
  const { over, open } = place;
  const pickers = usePickers(phone, inView, open);
  const { modal, goneView } = pickers;
  const envs = useEnvironmentsPopup(phone, inView);
  const { popup } = envs;
  const start = useEnvironmentStart();
  const { picked, runsOn, setRunsOn, pickOnPage, pickInModal, made } = useNewChat({ phone, open, modal, closePicker: pickers.close, start });
  const views = { viewModal: pickers.viewModal, viewPopup: envs.viewPopup, viewGone: pickers.viewGone };
  useLastChat(place, views);
  const toList = usePhoneHistory(phone, inView, over, views);
  const chatHeld = useChatHeld(phone, toList);
  // On a phone the list shows, no view over it, in a hidden frame too: the shell takes its parts away there by itself.
  useShellParts(phone && shown && !over && !modal && !popup);

  // A row's press: its chat, a new entry, on a phone its view over the list.
  const openChat = (chatId: string) => router.history.push(chatHref(router.history.location.href, chatId), phone ? OVER_LIST : {});

  return (
    <ChatsFrame
      phone={phone}
      shown={shown}
      inView={inView}
      over={over}
      covered={goneView}
      list={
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
      }
      picker={
        modal ? <EnvPicker form="modal" pilot folders onPick={pickInModal} onClose={pickers.close} opener={pickers.opener} testId="chats.new.picker" /> : null
      }
      popup={popup ? <EnvPopup onClose={envs.closePopup} opener={envs.popupOpener} testId="chats.envs.popup" /> : null}
    >
      <ConversationHead phone={phone} open={open} picked={picked} covered={goneView} onBack={toList} />
      {open === null ? (
        <NewChat picked={picked} onPick={pickOnPage} runsOn={runsOn} onRunsOn={setRunsOn} onMade={made} />
      ) : (
        <ChatConversation key={open} chatId={open} picking={pickers.goneShown} onPicking={pickers.gonePicking} onHeld={chatHeld} />
      )}
    </ChatsFrame>
  );
}

/** Asks Pilot's start of an environment for a person, which goes on in the background; one function for good. */
function useEnvironmentStart(): (environmentId: string) => void {
  const { mutate } = usePostEnvironmentsStartByEnvId();
  return useCallback((environmentId) => mutate({ path: { env_id: environmentId } }), [mutate]);
}

interface ConversationHeadProps extends Omit<ConversationHeadFrameProps, 'children'> {
  /** The chat open, null for a new chat. */
  open: string | null;
  /** A new chat's pick. */
  picked: Pick | null;
}

/** The conversation's head: a new chat's titles, or the open chat's. */
function ConversationHead({ open, picked, ...frame }: ConversationHeadProps) {
  return (
    <ConversationHeadFrame {...frame}>
      {open === null ? (
        <NewChatTitles line={picked === null ? null : <PickLine picked={picked} />} />
      ) : (
        <ChatTitles chatId={open} marked={frame.phone} />
      )}
    </ConversationHeadFrame>
  );
}

interface ConversationHeadFrameProps {
  phone: boolean;
  /** Under the gone environment's picker's view, out of sight. */
  covered: boolean;
  onBack: () => void;
  /** The titles. */
  children: ReactNode;
}

/** The head itself around its titles: on a phone the arrow back before them. */
export function ConversationHeadFrame({ phone, covered, onBack, children }: ConversationHeadFrameProps) {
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
      {children}
    </header>
  );
}

/** A new chat's titles: "New chat" over the `line` a pick puts under it, null before one, its height kept. */
export function NewChatTitles({ line }: { line: ReactNode }) {
  return (
    <div className="cv-titles">
      <div className="cv-title-row">
        <h1 className="cv-title" data-testid="chats.title">
          New chat
        </h1>
      </div>
      {line ?? <div className="cv-line" data-testid="chats.line" />}
    </div>
  );
}

/** The line under "New chat" once a pick put something there, the environment's name followed live. */
function PickLine({ picked }: { picked: Pick }) {
  return <PickedLine picked={picked} fleet={useFleet()} />;
}

/** That line itself, the environment's name the `fleet`'s, or the pick's own where the fleet has it no longer. */
export function PickedLine({ picked, fleet }: { picked: Pick; fleet: Fleet | undefined }) {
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
