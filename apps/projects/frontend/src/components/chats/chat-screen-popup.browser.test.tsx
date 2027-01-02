/**
 * The Environments popup on Chat's screen (F177.1 to F177.3), on the router alone: KubeCoder's icon
 * beside New chat, pressed while the popup is open; the popup over the screen and its head; the ways
 * it closes, with the screen out of sight and the window crossing a phone's width among them, and
 * that it opens on the default list every time; and on a phone a screen of its own over the list,
 * opened from its head. The screen here is the app's by its parts, its hooks in the app's order; that
 * the app draws them so on the server's fleet, and a phone's Back, are tests/chats/popup.spec.ts's.
 */

import { useRef, useState } from 'react';
import { useRouterState } from '@tanstack/react-router';
import { expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { usePhone } from 'pilot-ui';
import { ChatListFrame } from '@/components/chats/chat-list';
import { ConversationHeadFrame, NewChatTitles } from '@/components/chats/chat-screen';
import { ChatsFrame } from '@/components/chats/chats-frame';
import { EnvPickerSheet } from '@/components/environments/env-picker';
import { useChatAddress, useEnvironmentsPopup, useLastChat, usePhoneHistory, usePickers } from '@/hooks/use-chat-screen';
import { boxOf } from 'pilot-ui/testing/boxes';
import { EnvsOn } from '@/testing/env-popup';
import { environment } from '@/testing/fleet';
import { SaysInView } from '@/testing/in-view';
import { mount } from '@/testing/mount';
import { scaleOf } from '@/testing/prose';
import '@/components/chats/chats.css';

/** A phone's zoom until a size is picked, 107 % (pilot-ui's size.ts). */
const PHONE_ZOOM = 32 / 30;

const FLEET = [environment('camp'), environment('store', { managed_by: 'pilot' })];

const noPick = () => console.error('The test picks nothing');
const noRead = () => Promise.reject(new Error('The test reads no folders'));

/** Chat's screen (chat-screen.tsx) on a new chat's head, `shown` whether it is the one that shows, in a frame that is `frameShown`, with the address it stands at. */
function Screen({ shown = true, frameShown = true }: { shown?: boolean; frameShown?: boolean }) {
  const phone = usePhone();
  const inView = shown && frameShown;
  const place = useChatAddress(phone);
  const pickers = usePickers(phone, inView, place.open);
  const envs = useEnvironmentsPopup(phone, inView);
  const views = { viewModal: pickers.viewModal, viewPopup: envs.viewPopup, viewGone: pickers.viewGone };
  useLastChat(place, views);
  const toList = usePhoneHistory(phone, inView, place.over, views);
  const address = useRouterState({ select: (state) => state.location.href });
  const pane = useRef<HTMLDivElement>(null);
  const [find, setFind] = useState('');
  return (
    <div className="h-window flex flex-col">
      <output hidden data-testid="address">
        {address}
      </output>
      <div className="screen-stack">
        <ChatsFrame
          phone={phone}
          shown={shown}
          inView={inView}
          over={place.over}
          covered={false}
          list={
            <ChatListFrame
              phone={phone}
              newChat={pickers.newChat}
              environments={envs.environments}
              picking={pickers.modal}
              popup={envs.popup}
              onNewChat={pickers.openPicker}
              onEnvironments={envs.openPopup}
              find={find}
              onFind={setFind}
              pane={pane}
            >
              {null}
            </ChatListFrame>
          }
          picker={
            pickers.modal ? (
              <EnvPickerSheet
                form="modal"
                pilot
                folders
                fleet={{ read: true, environments: FLEET }}
                readFolders={noRead}
                onPick={noPick}
                onClose={pickers.close}
                opener={pickers.opener}
                testId="modal"
              />
            ) : null
          }
          popup={envs.popup ? <EnvsOn environments={FLEET} onClose={envs.closePopup} opener={envs.popupOpener} testId="envs" /> : null}
        >
          <ConversationHeadFrame phone={phone} covered={false} onBack={toList}>
            <NewChatTitles line={null} />
          </ConversationHeadFrame>
          <SaysInView />
        </ChatsFrame>
      </div>
    </div>
  );
}

/** The screen as Chat's tab enters it, at `#chat/`, by its parts. */
async function chat() {
  const screen = await mount(<Screen />, { at: '/#chat/' });
  const popup = (part: string) => screen.getByTestId(`envs.${part}`);
  return {
    /** Another screen shows, or this one again. */
    show: (shown: boolean) => screen.rerender(<Screen shown={shown} />),
    /** The shell hides the page's frame, or shows it again. */
    showFrame: (frameShown: boolean) => screen.rerender(<Screen frameShown={frameShown} />),
    at: (address: string) => expect.element(screen.getByTestId('address')).toHaveTextContent(address),
    root: screen.getByTestId('chats'),
    list: screen.getByTestId('chats.list'),
    newChat: screen.getByTestId('chats.list.new'),
    /** KubeCoder's icon. */
    icon: screen.getByTestId('chats.list.envs'),
    title: screen.getByTestId('chats.title'),
    says: screen.getByTestId('in-view'),
    /** New chat's picker. */
    modal: screen.getByTestId('modal'),
    popup: {
      root: screen.getByTestId('envs'),
      title: popup('title'),
      description: popup('description'),
      swap: popup('swap'),
      help: popup('help'),
      close: popup('close'),
      exit: popup('exit'),
      env: (id: string) => screen.css(`[data-testid="envs.env"][data-env-id="${id}"]`),
    },
  };
}

test('KubeCoder’s icon beside New chat opens it over the screen, pressed while it is open', async () => {
  const { root, newChat, icon, popup } = await chat();

  await expect.element(icon).toHaveAttribute('title', 'Environments');
  await expect.element(icon).toHaveAttribute('aria-expanded', 'false');
  expect(boxOf(icon).left - boxOf(newChat).right).toBe(4);

  await icon.click();
  await expect.element(popup.root).toHaveAttribute('role', 'dialog');
  await expect.element(popup.root).toHaveFocus();
  await expect.element(icon).toHaveAttribute('aria-expanded', 'true');
  await expect.element(icon).toHaveClass('on');

  // 90 % of the screen's width up to 640 px, up to 560 px tall, centred both ways over it.
  const [screen, frame] = [boxOf(root), boxOf(popup.root)];
  expect([frame.width, frame.height]).toEqual([Math.min(screen.width * 0.9, 640), Math.min(560, screen.height - 32)]);
  expect(Math.abs(frame.x + frame.width / 2 - (screen.x + screen.width / 2))).toBeLessThan(1);
  expect(Math.abs(frame.y + frame.height / 2 - (screen.y + screen.height / 2))).toBeLessThan(1);

  // Its head: the title, the eye, Help and the cross.
  await expect.element(popup.title).toHaveTextContent('Environments');
  await expect.element(popup.swap).toHaveAttribute('title', 'Show hidden environments');
  await expect.element(popup.help).toHaveAttribute('title', 'Open Help');
  await expect.element(popup.help).toHaveAttribute('href', 'https://kubecoder.home/help/');
  await expect.element(popup.help).toHaveAttribute('target', '_blank');
  await expect.element(popup.close).toHaveAttribute('title', 'Close (Esc)');
  expect(popup.exit.query()).toBeNull();
});

test('closes on its cross, Esc, a press outside and its icon again, opening on the default list each time', async () => {
  const { newChat, icon, title, modal, popup } = await chat();

  // The cross, the focus back on the icon, the icon no longer pressed.
  await icon.click();
  await popup.close.click();
  await expect.element(popup.root).not.toBeInTheDocument();
  await expect.element(icon).toHaveFocus();
  await expect.element(icon).toHaveAttribute('aria-expanded', 'false');
  await expect.element(icon).not.toHaveClass('on');

  // Esc on the hidden list, the eye become Back and keeping the focus; it opens on the default list again.
  await icon.click();
  await popup.swap.click();
  await expect.element(popup.description).toHaveTextContent('hidden');
  await expect.element(popup.env('store')).toBeVisible();
  expect(popup.env('camp').query()).toBeNull();
  await expect.element(popup.swap).toHaveAttribute('title', 'Back');
  await expect.element(popup.swap).toHaveFocus();
  await userEvent.keyboard('{Escape}');
  await expect.element(popup.root).not.toBeInTheDocument();
  await icon.click();
  await expect.element(popup.swap).toHaveAttribute('title', 'Show hidden environments');
  await expect.element(popup.env('camp')).toBeVisible();
  expect(popup.env('store').query()).toBeNull();

  // Its icon pressed again.
  await icon.click();
  await expect.element(popup.root).not.toBeInTheDocument();

  // A press outside it, on the page's title.
  await icon.click();
  await expect.element(popup.root).toBeVisible();
  await title.click();
  await expect.element(popup.root).not.toBeInTheDocument();

  // New chat pressed while it is open: it closes, and the picker opens.
  await icon.click();
  await expect.element(popup.root).toBeVisible();
  await newChat.click();
  await expect.element(popup.root).not.toBeInTheDocument();
  await expect.element(modal).toBeVisible();
});

test('closes as the screen goes out of sight, no press in the page, and stays closed as it comes back', async () => {
  const { show, root, icon, popup } = await chat();

  await icon.click();
  await expect.element(popup.root).toBeVisible();
  await show(false);
  await expect.element(root).toHaveAttribute('inert');
  expect(popup.root.query()).toBeNull();
  await show(true);
  await expect.element(root).not.toHaveAttribute('inert');
  expect(popup.root.query()).toBeNull();
  await expect.element(icon).toHaveAttribute('aria-expanded', 'false');
});

test('closes as the shell hides the page’s frame, where what lies in the screen is out of view and laid out as it was', async () => {
  const { showFrame, root, icon, says, popup } = await chat();

  await icon.click();
  await expect.element(popup.root).toBeVisible();
  await expect.element(says).toHaveTextContent('in view');
  await showFrame(false);
  await expect.element(popup.root).not.toBeInTheDocument();
  await expect.element(says).toHaveTextContent('out of view');
  await expect.element(root).toBeVisible();
  await expect.element(root).not.toHaveAttribute('inert');
  await showFrame(true);
  expect(popup.root.query()).toBeNull();
});

test('closes as the window crosses a phone’s width', async () => {
  const { icon, title, popup } = await chat();

  await icon.click();
  await expect.element(popup.root).toBeVisible();
  await page.viewport(390, 844);
  await expect.element(title).toHaveTextContent('New chat');
  await expect.element(popup.root).not.toBeInTheDocument();
});

test('on a phone it is a screen of its own over Chat’s list, opened from its head, its arrow back at its left and no cross; its arrow and Esc close it', async () => {
  await page.viewport(390, 844);
  const { root, list, icon, popup } = await chat();

  await icon.click();
  await expect.element(popup.root).toBeVisible();
  expect(boxOf(popup.root)).toEqual(boxOf(root));
  expect(getComputedStyle(popup.root.element()).boxShadow).toBe('none');
  expect(popup.close.query()).toBeNull();
  await expect.element(popup.exit).toHaveAttribute('aria-label', 'Close');
  expect(boxOf(popup.exit).x).toBeLessThan(boxOf(popup.title).x);
  expect(parseFloat(getComputedStyle(popup.title.element()).fontSize)).toBe(scaleOf('--text-lg'));

  // A row 40 px with no tooltip.
  expect(boxOf(popup.env('camp')).height).toBeCloseTo(40 * PHONE_ZOOM, 1);
  await expect.element(popup.env('camp')).not.toHaveAttribute('title');

  // Its arrow on the hidden list, then Esc; it opens on the default list again.
  await popup.swap.click();
  await expect.element(popup.description).toHaveTextContent('hidden');
  await popup.exit.click();
  await expect.element(popup.root).not.toBeInTheDocument();
  await expect.element(list).toBeVisible();
  await icon.click();
  await expect.element(popup.swap).toHaveAttribute('title', 'Show hidden environments');
  await userEvent.keyboard('{Escape}');
  await expect.element(popup.root).not.toBeInTheDocument();
  await expect.element(list).toBeVisible();
});

test('on a phone it closes as the window leaves a phone’s width, `#chat/` a new chat beside the list then', async () => {
  await page.viewport(390, 844);
  const { at, list, icon, title, popup } = await chat();

  await icon.click();
  await expect.element(popup.root).toBeVisible();
  await page.viewport(1280, 720);
  await expect.element(popup.root).not.toBeInTheDocument();
  await at('/#chat/new');
  await expect.element(title).toHaveTextContent('New chat');
  await expect.element(title).toBeVisible();
  await expect.element(list).toBeVisible();
});
