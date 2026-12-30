/**
 * A new chat's pick up to its first Send (use-new-chat.ts), on Chat's screen by its parts: a pick the
 * page form completes while New chat's modal stands waits, asking no start (F179.1, F176.7). The later
 * act wins: the modal's pick replaces it, and the modal closed but by a pick lets it land, its start
 * asked then. What a pick puts under "New chat" is chat-screen-line.browser.test.tsx's; that it gives
 * the field the focus, and the first Send, are tests/chats/new-chat.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { NewChatTitles, PickedLine } from '@/components/chats/chat-screen';
import { EnvPickerSheet, type Pick } from '@/components/environments/env-picker';
import { useChatAddress, usePickers } from '@/hooks/use-chat-screen';
import type { FoldersRead } from '@/hooks/use-folder-pick';
import { useNewChat } from '@/hooks/use-new-chat';
import type { FleetEnvironment } from '@/lib/fleet';
import { WholeChatList } from '@/testing/chats';
import { pickerIn } from '@/testing/env-picker';
import { environment } from '@/testing/fleet';
import { held } from 'pilot-ui/testing/held';
import { mount } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';

/** Its folders are read once the test says so; each of the others has the one, taken at once. */
const HELD = environment('held', { status: 'stopped' });
const FLEET = { read: true, environments: [HELD, environment('other')] };

interface ScreenProps {
  readFolders: (env: FleetEnvironment) => Promise<FoldersRead>;
  start: (environmentId: string) => void;
  /** The page form completed a pick. */
  onPage: (pick: Pick) => void;
}

/** Chat's screen (chat-screen.tsx) at a new chat off a phone. */
function Screen({ readFolders, start, onPage }: ScreenProps) {
  const { open } = useChatAddress(false);
  const pickers = usePickers(false, true, open);
  const { picked, pickOnPage, pickInModal } = useNewChat({ phone: false, open, modal: pickers.modal, closePicker: pickers.close, start });
  const picker = { pilot: true, folders: true, fleet: FLEET, readFolders } as const;
  return (
    <>
      <ShellKeys />
      <WholeChatList
        chats={[]}
        onNewChat={pickers.openPicker}
        picker={
          pickers.modal ? (
            <EnvPickerSheet
              form="modal"
              {...picker}
              onPick={pickInModal}
              onClose={pickers.close}
              opener={(target) => target.closest('[data-testid="chats.list.new"]') !== null}
              testId="modal"
            />
          ) : null
        }
      >
        <NewChatTitles line={picked === null ? null : <PickedLine picked={picked} fleet={FLEET} />} />
        {picked === null && (
          <EnvPickerSheet
            form="page"
            {...picker}
            onPick={(pick) => {
              pickOnPage(pick);
              onPage(pick);
            }}
            testId="page"
          />
        )}
      </WholeChatList>
    </>
  );
}

/** The page form's pick of the environment held, completed while New chat's modal stands: the modal open still, nothing under "New chat" and no start asked. */
async function completedUnderTheModal() {
  const read = held();
  const [start, onPage] = [vi.fn(), vi.fn()];
  const readFolders = (env: FleetEnvironment) => (env === HELD ? read.promise : Promise.resolve()).then(() => ({ folders: [`/work/${env.env_id}`] }));
  const screen = await mount(<Screen readFolders={readFolders} start={start} onPage={onPage} />, { at: '/#chat/new' });
  const part = (name: string) => screen.getByTestId(`chats.${name}`);
  const parts = {
    starts: () => start.mock.calls.flat(),
    newChat: part('list.new'),
    line: part('line'),
    pilot: part('line.pilot'),
    env: part('line.env'),
    folder: part('line.folder'),
    page: pickerIn(screen, 'page'),
    modal: pickerIn(screen, 'modal'),
  };
  await parts.page.env('held').click();
  await expect.element(parts.page.skeleton).toHaveLength(2);
  await parts.newChat.click();
  await expect.element(parts.modal.root).toBeVisible();

  read.resolve();
  await expect.poll(() => onPage.mock.calls).toEqual([[{ env: HELD, folder: '/work/held' }]]);
  await expect.element(parts.modal.root).toBeVisible();
  await expect.element(parts.line).toHaveTextContent('');
  expect(parts.starts()).toEqual([]);
  return parts;
}

test('a pick the page form completes under New chat’s modal waits, and the modal’s pick of Pilot replaces it, asking no start; a later pick of an environment asks its own', async () => {
  const { starts, newChat, line, pilot, env, folder, page, modal } = await completedUnderTheModal();
  await modal.pilot.click();
  await expect.element(modal.root).not.toBeInTheDocument();
  await expect.element(pilot).toHaveTextContent('Pilot');
  await expect.element(line).toHaveAttribute('title', 'Pilot');
  expect(env.query()).toBeNull();
  expect(page.root.query()).toBeNull();
  expect(starts()).toEqual([]);

  await newChat.click();
  await modal.env('other').click();
  await expect.element(folder).toHaveTextContent('other');
  expect(starts()).toEqual(['other']);
});

test('the modal’s pick of another environment replaces the one that waits, asking that one’s start alone', async () => {
  const { starts, env, folder, modal } = await completedUnderTheModal();
  await modal.env('other').click();
  await expect.element(modal.root).not.toBeInTheDocument();
  await expect.element(env).toHaveTextContent('other');
  await expect.element(folder).toHaveTextContent('other');
  expect(starts()).toEqual(['other']);
});

test.each(['its cross', 'Esc'])('the pick that waits lands under “New chat” as the modal closes by %s, its start asked then', async (by) => {
  const { starts, env, folder, page, modal } = await completedUnderTheModal();
  if (by === 'Esc') await userEvent.keyboard('{Escape}');
  else await modal.close.click();
  await expect.element(modal.root).not.toBeInTheDocument();
  await expect.element(env).toHaveTextContent('held');
  await expect.element(folder).toHaveTextContent('held');
  expect(page.root.query()).toBeNull();
  expect(starts()).toEqual(['held']);
});
