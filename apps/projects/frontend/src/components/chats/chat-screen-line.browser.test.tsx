/**
 * What a pick puts under "New chat" on Chat's screen (F176.14, F179.2), and the start it asks (F176.7),
 * on the router alone: Pilot, or the environment, by its name as the fleet has it, and the folder; an
 * environment's start asked as its folder is picked, once, never by its row's press, the one folder a
 * read gives taken at once; on a phone in the new chat's head. The folder screen itself is
 * `env-picker-folders.browser.test.tsx`'s; that the folders and the start are the server's is
 * tests/chats/folders.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { ChatColumn } from '@/components/chat/chat-column';
import { NOWHERE } from '@/components/chat/composer';
import { ConversationHeadFrame, NewChatTitles, PickedLine } from '@/components/chats/chat-screen';
import { EnvPickerSheet } from '@/components/environments/env-picker';
import { useChatAddress, usePickers } from '@/hooks/use-chat-screen';
import type { FoldersRead } from '@/hooks/use-folder-pick';
import { useNewChat } from '@/hooks/use-new-chat';
import { usePhone } from '@/hooks/use-phone';
import type { FleetEnvironment } from '@/lib/fleet';
import { boxOf } from 'pilot-ui/testing/boxes';
import { Box } from '@/testing/chat';
import { WholeChatList } from '@/testing/chats';
import { pickerIn } from '@/testing/env-picker';
import { environment } from '@/testing/fleet';
import { mount } from '@/testing/mount';

interface ScreenProps {
  environments: FleetEnvironment[];
  /** The folders every environment has. */
  folders: string[];
  start: (environmentId: string) => void;
}

/** Chat's screen (chat-screen.tsx) at a new chat, or on a phone at its list, on the fleet and the folders given. */
function Screen({ environments, folders, start }: ScreenProps) {
  const phone = usePhone();
  const { over, open } = useChatAddress(phone);
  const pickers = usePickers(phone, true, open);
  const { picked, pickOnPage, pickInModal } = useNewChat({ phone, open, modal: pickers.modal, closePicker: pickers.close, start });
  const fleet = { read: true, environments };
  const picker = { pilot: true, folders: true, fleet, readFolders: (): Promise<FoldersRead> => Promise.resolve({ folders }) } as const;
  return (
    <WholeChatList
      chats={[]}
      over={over}
      onNewChat={pickers.openPicker}
      picker={
        pickers.modal ? (
          <EnvPickerSheet form="modal" {...picker} onPick={pickInModal} onClose={pickers.close} opener={(target) => target.closest('[data-testid="chats.list.new"]') !== null} testId="modal" />
        ) : null
      }
    >
      <ConversationHeadFrame phone={phone} covered={false} onBack={() => console.error('The test goes back to no list')}>
        <NewChatTitles line={picked === null ? null : <PickedLine picked={picked} fleet={fleet} />} />
      </ConversationHeadFrame>
      <ChatColumn home="feed" covered={false} composer={<Box home="feed" off={picked === null ? NOWHERE : undefined} />} testId="chats.chat">
        {picked === null && (
          <div className="cn">
            <EnvPickerSheet form="page" {...picker} onPick={pickOnPage} testId="page" />
          </div>
        )}
      </ChatColumn>
    </WholeChatList>
  );
}

/** The screen by its parts, and the environments whose start it asked, in order. */
async function newChat(given: Omit<ScreenProps, 'start'>, at = '/#chat/new') {
  const start = vi.fn();
  const screen = await mount(<Screen {...given} start={start} />, { at });
  const part = (name: string) => screen.getByTestId(`chats.${name}`);
  return {
    /** The fleet as it stands from now on. */
    fleet: (environments: FleetEnvironment[]) => screen.rerender(<Screen {...given} environments={environments} start={start} />),
    starts: () => start.mock.calls.flat(),
    newChat: part('list.new'),
    head: part('head'),
    title: part('title'),
    line: part('line'),
    pilot: part('line.pilot'),
    env: part('line.env'),
    folder: part('line.folder'),
    page: pickerIn(screen, 'page'),
    modal: pickerIn(screen, 'modal'),
  };
}

test('a folder’s press puts the environment and the folder under “New chat”, the page form gone, and asks its start then, once', async () => {
  const { starts, page: picker, title, line, env, folder } = await newChat({ environments: [environment('camp', { name: 'The-Camp' })], folders: ['/work/Example', '/work/Example/bot'] });
  await picker.env('camp').click();
  await expect.element(picker.folderRows).toHaveLength(2);
  await expect.element(line).toHaveTextContent('');
  expect(starts()).toEqual([]);

  await picker.folder('/work/Example/bot').click();
  await expect.element(picker.root).not.toBeInTheDocument();
  await expect.element(title).toHaveTextContent('New chat');
  await expect.element(env).toHaveTextContent('The-Camp');
  await expect.element(folder).toHaveTextContent('Example/bot');
  await expect.element(line).toHaveAttribute('title', 'The-Camp · Example/bot');
  await expect.element(line).toHaveTextContent('The-CampExample/bot');
  expect(starts()).toEqual(['camp']);
});

test('one folder alone is the pick, taken at once: the page form gone, the environment’s start asked then', async () => {
  const { starts, page: picker, env, folder } = await newChat({ environments: [environment('camp', { status: 'stopped' })], folders: ['/work/Solo'] });
  expect(starts()).toEqual([]);
  await picker.env('camp').click();
  await expect.element(env).toHaveTextContent('camp');
  await expect.element(folder).toHaveTextContent('Solo');
  expect(picker.root.query()).toBeNull();
  expect(starts()).toEqual(['camp']);
});

test('the line shows Pilot, or the environment and the folder, another pick being New chat’s', async () => {
  const { starts, newChat: opener, page: picker, modal, line, pilot, env, folder } = await newChat({ environments: [environment('camp')], folders: ['/work/Example'] });
  await picker.pilot.click();
  await expect.element(pilot).toHaveTextContent('Pilot');
  await expect.element(line).toHaveAttribute('title', 'Pilot');
  await expect.element(line.css('svg.icon')).toHaveLength(1);
  expect(starts()).toEqual([]);

  await opener.click();
  await modal.env('camp').click();
  await expect.element(modal.root).not.toBeInTheDocument();
  expect(pilot.query()).toBeNull();
  await expect.element(env).toHaveTextContent('camp');
  await expect.element(folder).toHaveTextContent('Example');
  expect(starts()).toEqual(['camp']);
});

test('the line takes a rename at once, an id with no name standing in mono', async () => {
  const camp = environment('camp-1', { name: null });
  const { fleet, starts, page: picker, line, env } = await newChat({ environments: [camp], folders: ['/work/Example'] });
  await picker.env('camp-1').click();
  await expect.element(env).toHaveTextContent('camp-1');
  await expect.element(env).toHaveClass('mono');
  await expect.element(line).toHaveAttribute('title', 'camp-1 · Example');

  await fleet([{ ...camp, name: 'The-Camp' }]);
  await expect.element(env).toHaveTextContent('The-Camp');
  await expect.element(env).not.toHaveClass('mono');
  await expect.element(line).toHaveAttribute('title', 'The-Camp · Example');
  expect(starts()).toEqual(['camp-1']);
});

test('on a phone a folder’s pick closes New chat’s view and its line stands in the head, under the title', async () => {
  await page.viewport(390, 844);
  const { starts, newChat: opener, modal, page: onPage, head, title, line } = await newChat(
    { environments: [environment('camp', { status: 'stopped' })], folders: ['/work/Example', '/work/ExampleSpecs'] },
    '/#chat/',
  );
  await opener.click();
  await modal.env('camp').click();
  await expect.element(modal.folderRows).toHaveLength(2);
  expect(starts()).toEqual([]);
  await modal.folder('/work/ExampleSpecs').click();
  await expect.element(modal.root).not.toBeInTheDocument();
  expect(onPage.root.query()).toBeNull();
  expect(starts()).toEqual(['camp']);
  await expect.element(head.getByTestId('chats.line.folder')).toHaveTextContent('ExampleSpecs');
  expect(boxOf(line).top).toBeGreaterThanOrEqual(boxOf(title).bottom);
});
