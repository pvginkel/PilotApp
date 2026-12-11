/**
 * The Chat screen (F175), a module of its own, which the shell loads as an address first names it:
 * a new chat's page, `#chat/new`, which every Chat address shows, reached by its address with no
 * tab in the top bar. Out of sight it lies under the screen that shows, its visibility off and
 * inert, and what lies under it is out of view (`ScreenInView`).
 *
 * Its head, on the side's tint, "New chat" over the line a pick puts under it, which keeps its
 * height while nothing is picked (F179.2), and New chat at its right end, which opens the picker as
 * a modal over the conversation column, its Pilot row first (F179.1). Under it the column holds the
 * picker's page form, centred both ways, 90 % of the column's text width and 560 px high, until a
 * pick takes it away (F176.1). A pick on either form puts what it chose on the line: the environment
 * and the folder in their one form (F176.14), the environment's name as the fleet has it now, or
 * Pilot's mark and "Pilot"; another pick is New chat's. It lives in the page alone: a reload shows
 * nothing picked. The modal closes on a pick, on its cross, Esc, a press outside it or on New chat
 * again, and as the screen goes out of sight; closed but by a pick it changes nothing.
 *
 * On a phone it is a new chat's view over the home (F175.6, F176.12): its entry lies on the home's,
 * put under it where it does not, its head a view's, the arrow back at its left, the pick's line
 * inside it under "New chat"; the page form
 * stands across the view under the head. The modal is a view of its own, an entry in the browser's
 * history over the page's, which its arrow, Esc and Back take off, and a window that crosses a
 * phone's width closes it.
 */

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useRouter, useRouterState } from '@tanstack/react-router';
import { ArrowLeft, MessageSquarePlus } from 'lucide-react';
import { EnvPicker, type Pick } from '@/components/environments/env-picker';
import { EnvWhere, PilotWhere } from '@/components/environments/env-where';
import { useFleet } from '@/hooks/use-fleet';
import { usePhone } from '@/hooks/use-phone';
import { putHomeUnder } from '@/hooks/use-phone-home';
import { ScreenInView } from '@/hooks/use-screens';
import { whereText } from '@/lib/fleet';
import './chats.css';

declare module '@tanstack/react-router' {
  interface HistoryState {
    /** On a phone, the picker's view over the page. */
    envPicker?: boolean;
  }
}

export function ChatScreen({ shown }: { shown: boolean }) {
  const phone = usePhone();
  const router = useRouter();
  const [picked, setPicked] = useState<Pick | null>(null);
  // Off a phone the modal is the page's; on one, its entry in the history.
  const [deskModal, setDeskModal] = useState(false);
  const viewModal = useRouterState({ select: (state) => state.location.state.envPicker === true });
  if (deskModal && (!shown || phone)) setDeskModal(false);
  const modal = phone ? viewModal : deskModal;
  const newChat = useRef<HTMLButtonElement>(null);

  useLayoutEffect(() => {
    if (!phone || !shown) return;
    const { href, state } = router.history.location;
    if (state.overHome !== true) putHomeUnder(router.history, [{ href, state: { ...state, overHome: true } }]);
  }, [phone, shown, router]);
  // A window that crosses a phone's width takes the view's entry off.
  useEffect(() => {
    if (!phone && viewModal) router.history.back();
  }, [phone, viewModal, router]);

  const open = () => {
    if (!phone) setDeskModal(true);
    else router.history.push(router.history.location.href, { ...router.history.location.state, envPicker: true });
  };
  const close = useCallback(() => {
    if (phone) router.history.back();
    else setDeskModal(false);
  }, [phone, router]);
  const opener = useCallback((target: Element) => newChat.current!.contains(target), []);
  const pick = (chosen: Pick) => {
    if (modal) close();
    setPicked(chosen);
  };

  return (
    <ScreenInView value={shown}>
      <section className={shown ? 'chats' : 'chats away'} inert={!shown} aria-label="Chat" data-testid="chats">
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
            <div className="cv-titles">
              <h1 className="cv-title" data-testid="chats.title">
                New chat
              </h1>
              {picked === null ? <div className="cv-line" data-testid="chats.line" /> : <PickLine picked={picked} />}
            </div>
            <button
              ref={newChat}
              type="button"
              className="btn btn-ghost btn-icon cv-new"
              onClick={open}
              title="New chat"
              aria-label="New chat"
              aria-haspopup="dialog"
              aria-expanded={modal}
              data-testid="chats.new"
            >
              <MessageSquarePlus className="icon" aria-hidden="true" />
            </button>
          </header>
          <div className="cv-feed">
            <div className="cv-inner">
              {picked === null && (
                <div className="cn">
                  <EnvPicker form="page" pilot onPick={pick} testId="chats.picker" />
                </div>
              )}
            </div>
          </div>
          {modal && <EnvPicker form="modal" pilot onPick={pick} onClose={close} opener={opener} testId="chats.new.picker" />}
        </main>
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
