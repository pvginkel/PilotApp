/**
 * A new chat's page and New chat's picker on Chat's screen (F176.1, F176.12, F179), on the router
 * alone: the page form under the head while nothing is picked, New chat's modal over the
 * conversation's column and how it closes, and on a phone the new chat and the picker each a view
 * over the list. The screen here is the app's by its parts, its hooks in the app's order; that the app
 * draws them so on the server's fleet is tests/chats/picker.spec.ts's and tests/chats/new-chat.spec.ts's.
 */

import { useRef, useState } from 'react';
import { useRouterState } from '@tanstack/react-router';
import { expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { usePhone } from 'pilot-ui';
import { ChatColumn } from '@/components/chat/chat-column';
import { NOWHERE } from '@/components/chat/composer';
import { ChatListFrame } from '@/components/chats/chat-list';
import { ConversationHeadFrame, NewChatTitles, PickedLine } from '@/components/chats/chat-screen';
import { ChatsFrame } from '@/components/chats/chats-frame';
import { EnvPickerSheet } from '@/components/environments/env-picker';
import { useChatAddress, useLastChat, usePhoneHistory, usePickers } from '@/hooks/use-chat-screen';
import { useNewChat } from '@/hooks/use-new-chat';
import type { Fleet } from '@/lib/fleet';
import { boxOf, FILLED, fromTheWindow } from 'pilot-ui/testing/boxes';
import { Box } from '@/testing/chat';
import { pickerIn } from '@/testing/env-picker';
import { environment } from '@/testing/fleet';
import { mount } from '@/testing/mount';
import { scaleOf } from '@/testing/prose';
import '@/components/chats/chats.css';

/** A phone's zoom until a size is picked, 107 % (pilot-ui's size.ts). */
const PHONE_ZOOM = 32 / 30;

const FLEET: Fleet = { read: true, environments: [environment('camp'), environment('store', { managed_by: 'pilot' })] };

const noStart = (id: string) => console.error(`The test asked no start of ${id}`);
const noRead = () => Promise.reject(new Error('The test reads no folders'));
const nothing = () => undefined;

/** Chat's screen (chat-screen.tsx) on a new chat, `shown` whether it is the one that shows, in a frame that is `frameShown`, with the address it stands at. */
function Screen({ shown = true, frameShown = true }: { shown?: boolean; frameShown?: boolean }) {
  const phone = usePhone();
  const inView = shown && frameShown;
  const place = useChatAddress(phone);
  const pickers = usePickers(phone, inView, place.open);
  const { picked, pickOnPage, pickInModal } = useNewChat({ phone, open: place.open, modal: pickers.modal, closePicker: pickers.close, start: noStart });
  const views = { viewModal: pickers.viewModal, viewPopup: false, viewGone: pickers.viewGone };
  useLastChat(place, views);
  const toList = usePhoneHistory(phone, inView, place.over, views);
  const address = useRouterState({ select: (state) => state.location.href });
  const environments = useRef<HTMLButtonElement>(null);
  const pane = useRef<HTMLDivElement>(null);
  const [find, setFind] = useState('');
  const lists = { pilot: true, folders: true, fleet: FLEET, readFolders: noRead } as const;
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
              environments={environments}
              picking={pickers.modal}
              popup={false}
              onNewChat={pickers.openPicker}
              onEnvironments={nothing}
              find={find}
              onFind={setFind}
              pane={pane}
            >
              {null}
            </ChatListFrame>
          }
          picker={
            pickers.modal ? (
              <EnvPickerSheet form="modal" {...lists} onPick={pickInModal} onClose={pickers.close} opener={pickers.opener} testId="modal" />
            ) : null
          }
          popup={null}
        >
          <ConversationHeadFrame phone={phone} covered={false} onBack={toList}>
            <NewChatTitles line={picked === null ? null : <PickedLine picked={picked} fleet={FLEET} />} />
          </ConversationHeadFrame>
          <ChatColumn home="feed" covered={false} composer={<Box home="feed" off={picked === null ? NOWHERE : undefined} />} testId="chats.chat">
            {picked === null && (
              <div className="cn">
                <EnvPickerSheet form="page" {...lists} onPick={pickOnPage} testId="page" />
              </div>
            )}
          </ChatColumn>
        </ChatsFrame>
      </div>
    </div>
  );
}

/** The screen as Chat's tab enters it, at `#chat/`, or at another address, by its parts. */
async function chat(at = '/#chat/') {
  const screen = await mount(<Screen />, { at });
  return {
    screen,
    /** Another screen shows, or this one again. */
    show: (shown: boolean) => screen.rerender(<Screen shown={shown} />),
    /** The shell hides the page's frame, or shows it again. */
    showFrame: (frameShown: boolean) => screen.rerender(<Screen frameShown={frameShown} />),
    at: (address: string) => expect.element(screen.getByTestId('address')).toHaveTextContent(address),
    root: screen.getByTestId('chats'),
    list: screen.getByTestId('chats.list'),
    newChat: screen.getByTestId('chats.list.new'),
    find: screen.getByTestId('chats.list.find'),
    conversation: screen.getByTestId('chats.conversation'),
    head: screen.getByTestId('chats.head'),
    back: screen.getByTestId('chats.back'),
    title: screen.getByTestId('chats.title'),
    line: screen.getByTestId('chats.line'),
    /** The column's text, what the page form stands across. */
    column: screen.getByTestId('chat'),
    page: pickerIn(screen, 'page'),
    modal: pickerIn(screen, 'modal'),
  };
}

test('a new chat has "New chat" over an empty line and the picker on its page, nine tenths of the column’s text width, centred across it', async () => {
  const { at, newChat, head, title, line, column, page: picker } = await chat();

  await at('/#chat/new');
  await expect.element(title).toHaveTextContent('New chat');
  await expect.element(line).toHaveTextContent('');
  await expect.element(newChat).toHaveAttribute('title', 'New chat');
  expect(head.getByRole('button').query()).toBeNull();

  // The page form: the session log's frame with no cross, "Environment", the Pilot row first.
  await expect.element(picker.root).toBeVisible();
  await expect.element(picker.root).not.toHaveAttribute('role');
  expect(picker.close.query()).toBeNull();
  expect(picker.back.query()).toBeNull();
  await expect.element(picker.title).toHaveTextContent('Environment');
  await expect.element(picker.find).toHaveAttribute('placeholder', 'Find an environment');
  await expect.element(picker.find).not.toHaveFocus();
  await expect.element(picker.first).toHaveTextContent('Chat with Pilot');
  await expect.element(picker.managed).toMatchTextContent('Managed environments');

  // 90 % of the column's text width, 560 px high, centred across the column.
  const [text, frame] = [boxOf(column), boxOf(picker.root)];
  expect(frame.height).toBe(560);
  expect(Math.abs(frame.width - (text.width - 48) * 0.9)).toBeLessThan(1);
  expect(Math.abs(frame.x + frame.width / 2 - (text.x + text.width / 2))).toBeLessThan(1);

  // The head keeps the height of the line a pick puts under the title.
  expect(boxOf(head).height).toBeGreaterThanOrEqual(60);

  // The Pilot row's pick is taken at once, and takes the page form away.
  await picker.pilot.click();
  await expect.element(picker.root).not.toBeInTheDocument();
  await expect.element(title).toHaveTextContent('New chat');
  await expect.element(line).toHaveTextContent('Pilot');
});

test('New chat opens the modal over the column, its Pilot row first, and a pick of it closes it', async () => {
  const { newChat, conversation, page: onPage, modal } = await chat();

  await newChat.click();
  await expect.element(modal.root).toHaveAttribute('role', 'dialog');
  await expect.element(newChat).toHaveAttribute('aria-expanded', 'true');
  await expect.element(modal.title).toHaveTextContent('Environment');
  await expect.element(modal.close).toHaveAttribute('title', 'Close (Esc)');
  await expect.element(modal.find).toHaveFocus();
  await expect.element(modal.first).toHaveTextContent('Chat with Pilot');

  // 420 by 440 px, centred in the conversation column.
  const [column, frame] = [boxOf(conversation), boxOf(modal.root)];
  expect([frame.width, frame.height]).toEqual([420, 440]);
  expect(Math.abs(frame.x + frame.width / 2 - (column.x + column.width / 2))).toBeLessThan(1);
  expect(Math.abs(frame.y + frame.height / 2 - (column.y + column.height / 2))).toBeLessThan(1);

  await modal.pilot.click();
  await expect.element(modal.root).not.toBeInTheDocument();
  expect(onPage.root.query()).toBeNull();
  await expect.element(newChat).toHaveAttribute('aria-expanded', 'false');
});

test('the modal closes on its cross, Esc, a press outside and New chat again, opening each time as new', async () => {
  const { newChat, find, page: onPage, modal } = await chat();

  // The cross, the focus back on New chat.
  await newChat.click();
  await modal.find.fill('zzz');
  await modal.close.click();
  await expect.element(modal.root).not.toBeInTheDocument();
  await expect.element(newChat).toHaveFocus();

  // Each opening on your environments with no text; Esc in the field closes it.
  await newChat.click();
  await expect.element(modal.find).toHaveValue('');
  await modal.managed.click();
  await expect.element(modal.title).toHaveTextContent('Managed environments');
  await userEvent.keyboard('{Escape}');
  await expect.element(modal.root).not.toBeInTheDocument();
  await expect.element(newChat).toHaveFocus();
  await newChat.click();
  await expect.element(modal.title).toHaveTextContent('Environment');
  await expect.element(modal.managed).toBeVisible();

  // Esc with the focus off the field.
  (modal.pilot.element() as HTMLElement).focus();
  await userEvent.keyboard('{Escape}');
  await expect.element(modal.root).not.toBeInTheDocument();

  // New chat pressed again.
  await newChat.click();
  await expect.element(modal.root).toBeVisible();
  await newChat.click();
  await expect.element(modal.root).not.toBeInTheDocument();

  // A press outside it closes it and does what it does: on the list's find field, which takes the focus.
  await newChat.click();
  await expect.element(modal.root).toBeVisible();
  await find.click();
  await expect.element(modal.root).not.toBeInTheDocument();
  await expect.element(find).toHaveFocus();

  // Closed but by a pick, it changed nothing.
  await onPage.find.fill('kept');
  await newChat.click();
  await modal.close.click();
  await expect.element(onPage.find).toHaveValue('kept');
  await expect.element(onPage.root).toBeVisible();
});

test('the modal closes as the screen goes out of sight, no press in the page, and stays closed as it comes back', async () => {
  const { show, root, newChat, modal } = await chat();

  await newChat.click();
  await expect.element(modal.root).toBeVisible();
  await show(false);
  await expect.element(root).toHaveAttribute('inert');
  expect(modal.root.query()).toBeNull();
  await show(true);
  await expect.element(root).not.toHaveAttribute('inert');
  expect(modal.root.query()).toBeNull();
  await expect.element(newChat).toHaveAttribute('aria-expanded', 'false');
});

test('the modal closes as the shell hides the page’s frame, and stays closed as it is shown again', async () => {
  const { showFrame, root, newChat, modal } = await chat();

  await newChat.click();
  await expect.element(modal.root).toBeVisible();
  await showFrame(false);
  await expect.element(modal.root).not.toBeInTheDocument();
  await expect.element(root).toBeVisible();
  await showFrame(true);
  expect(modal.root.query()).toBeNull();
});

test('the modal closes as the window crosses a phone’s width', async () => {
  const { newChat, title, modal } = await chat();

  await newChat.click();
  await expect.element(modal.root).toBeVisible();
  await page.viewport(390, 844);
  await expect.element(title).toHaveTextContent('New chat');
  await expect.element(modal.root).not.toBeInTheDocument();
});

test('on a phone a new chat with nothing picked is a view over the list, the page form across it under its head', async () => {
  await page.viewport(390, 844);
  const { list, conversation, head, back, title, line, column, page: picker } = await chat('/#chat/new');

  await expect.element(title).toHaveTextContent('New chat');
  await expect.element(line).toHaveTextContent('');
  await expect.element(back).toBeVisible();
  const [text, frame] = [boxOf(column), boxOf(picker.root)];
  expect(Math.abs(frame.width - (text.width - 24 * PHONE_ZOOM))).toBeLessThan(1);
  expect(frame.y).toBeGreaterThan(boxOf(head).y);
  expect(picker.back.query()).toBeNull();
  expect(fromTheWindow(conversation)).toEqual(FILLED);
  await expect.element(list).not.toBeVisible();
});

test('on a phone Esc is Back from a new chat, as its arrow is', async () => {
  await page.viewport(390, 844);
  const { at, newChat, conversation, back, list, modal } = await chat();
  await expect.element(list).toBeVisible();

  for (const leave of [() => back.click(), () => userEvent.keyboard('{Escape}')]) {
    await newChat.click();
    await modal.pilot.click();
    await at('/#chat/new');
    // The focus in no field.
    (document.activeElement as HTMLElement).blur();
    await leave();
    await expect.element(list).toBeVisible();
    expect(conversation.query()).toBeNull();
    await at('/#chat/');
  }
  // On the list Esc does nothing.
  await userEvent.keyboard('{Escape}');
  await expect.element(list).toBeVisible();
  await at('/#chat/');
});

test('on a phone New chat’s picker is a view of its own, its arrow going back a level and closing it, as Esc does', async () => {
  await page.viewport(390, 844);
  const { list, newChat, modal } = await chat();

  // The whole view, with no edge, shadow or cross; its arrow back at its left.
  await newChat.click();
  await expect.element(modal.root).toBeVisible();
  expect(modal.close.query()).toBeNull();
  await expect.element(modal.back).toHaveAttribute('aria-label', 'Close');
  expect(fromTheWindow(modal.root)).toEqual(FILLED);
  await expect.element(modal.root).toHaveStyle({ boxShadow: 'none' });
  expect(parseFloat(getComputedStyle(modal.title.element()).fontSize)).toBe(scaleOf('--text-lg'));

  // The arrow goes back a level, and on your environments closes it.
  await modal.managed.click();
  await expect.element(modal.back).toHaveAttribute('aria-label', 'Back to your environments');
  await modal.back.click();
  await expect.element(modal.title).toHaveTextContent('Environment');
  await modal.back.click();
  await expect.element(modal.root).not.toBeInTheDocument();
  await expect.element(list).toBeVisible();

  await newChat.click();
  await expect.element(modal.root).toBeVisible();
  await userEvent.keyboard('{Escape}');
  await expect.element(modal.root).not.toBeInTheDocument();
  await expect.element(list).toBeVisible();
});
