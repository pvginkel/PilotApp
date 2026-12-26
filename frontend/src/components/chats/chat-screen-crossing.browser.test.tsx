/**
 * A window that crosses a phone's width while the picker of a chat whose environment is gone stands
 * (F175.6, F176.12), on Chat's screen by its parts, on the router alone: its view on a phone comes off,
 * its entry with it, and its modal off one closes. That New chat's picker goes so on the app's own
 * screen is tests/chats/picker.spec.ts's, and what a crossing keeps tests/chats/crossing.spec.ts's.
 */

import { useRef } from 'react';
import { useRouterState } from '@tanstack/react-router';
import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { NOWHERE } from '@/components/chat/composer';
import { CLAUDE } from '@/components/chat/party';
import { GoneBar } from '@/components/chats/gone-environment';
import { EnvPickerSheet } from '@/components/environments/env-picker';
import { useChatAddress, useLastChat, usePhoneHistory, usePickers } from '@/hooks/use-chat-screen';
import { usePhone } from '@/hooks/use-phone';
import { Box } from '@/testing/chat';
import { chatOf, OpenedChat, WholeChatList } from '@/testing/chats';
import { mount } from '@/testing/mount';

const GONE = { id: 'camp', name: 'The camp', repo: 'example/Camp', gone: true };
const CHAT = chatOf('c1', { kind: 'environment', environment: GONE, cwd: '/work/Camp', running: false });

/** Chat's screen (chat-screen.tsx) on that chat, with the address it stands at. */
function Screen() {
  const phone = usePhone();
  const place = useChatAddress(phone);
  const pickers = usePickers(phone, true, place.open);
  const views = { viewModal: pickers.viewModal, viewPopup: false, viewGone: pickers.viewGone };
  useLastChat(place, views);
  const toList = usePhoneHistory(phone, true, place.over, views);
  const address = useRouterState({ select: (state) => state.location.href });
  const button = useRef<HTMLButtonElement>(null);
  return (
    <>
      <output hidden data-testid="address">
        {address}
      </output>
      <WholeChatList chats={[CHAT]} open={phone ? null : place.open} over={place.over}>
        <OpenedChat
          chat={CHAT}
          onBack={toList}
          composer={
            <Box home="feed" party={CLAUDE} off={NOWHERE}>
              <GoneBar environment={GONE} picking={pickers.goneShown} onPick={() => pickers.gonePicking(true)} button={button} />
            </Box>
          }
        />
        {pickers.goneShown && (
          <EnvPickerSheet
            form="modal"
            pilot={false}
            folders={false}
            repo={GONE.repo}
            fleet={{ read: true, environments: [] }}
            readFolders={() => Promise.reject(new Error('The test reads no folders'))}
            onPick={() => console.error('The test picks nothing')}
            onClose={() => pickers.gonePicking(false)}
            opener={(target) => button.current!.contains(target)}
            testId="gone"
          />
        )}
      </WholeChatList>
    </>
  );
}

test('closes the gone environment’s picker: its view comes off as the window leaves a phone’s width, its modal closes as the window comes to one', async () => {
  await page.viewport(390, 844);
  const screen = await mount(<Screen />, { at: '/#chat/c1' });
  const [address, picker] = [screen.getByTestId('address'), screen.getByTestId('gone')];
  const [bar, button, back, chat] = ['gone', 'gone.pick', 'back', 'chat'].map((part) => screen.getByTestId(`chats.${part}`));

  // The view on a phone comes off as the window leaves its width: the chat beside the list, its bar.
  await button.click();
  await expect.element(picker).toBeVisible();
  await page.viewport(1280, 720);
  await expect.element(picker).not.toBeInTheDocument();
  await expect.element(address).toHaveTextContent('/#chat/c1');
  await expect.element(screen.getByTestId('chats.list.row')).toHaveAttribute('aria-current', 'page');
  await expect.element(bar).toBeVisible();
  await expect.element(chat).toBeVisible();

  // The modal off a phone closes as the window comes to one: the chat's view, its bar.
  await button.click();
  await expect.element(picker).toBeVisible();
  await page.viewport(390, 844);
  await expect.element(back).toBeVisible();
  await expect.element(picker).not.toBeInTheDocument();
  await expect.element(address).toHaveTextContent('/#chat/c1');
  await expect.element(bar).toBeVisible();
  await expect.element(button).toHaveAttribute('aria-expanded', 'false');
});
