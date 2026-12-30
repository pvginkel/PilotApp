/**
 * A chat whose environment is gone (F180.5, F176.10, F176.12): over its composer, disabled whole, the
 * bar, and the picker the bar's button opens, on the chat's repository's environments alone, as the
 * modal over the column or on a phone as a view of its own; and that picker and New chat's one at a
 * time. That the bar comes as KubeCoder deletes the environment, and that a pick binds the chat on the
 * server and gives the composer back, are tests/chats/gone.spec.ts's; the picker's entry in a phone's
 * history is tests/chats/phone-conversation.spec.ts's.
 */

import { useRef } from 'react';
import { expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { NOWHERE } from '@/components/chat/composer';
import { CLAUDE } from '@/components/chat/party';
import { GoneBar } from '@/components/chats/gone-environment';
import { EnvPickerSheet, type EnvPick } from '@/components/environments/env-picker';
import { usePickers } from '@/hooks/use-chat-screen';
import { usePhone } from '@/hooks/use-phone';
import type { FleetEnvironment } from '@/lib/fleet';
import { boxOf } from 'pilot-ui/testing/boxes';
import { Box } from '@/testing/chat';
import { chatOf, OpenedChat, WholeChatList } from '@/testing/chats';
import { pickerIn } from '@/testing/env-picker';
import { environment } from '@/testing/fleet';
import { mount } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';

const REPO = 'example/Camp';
/** The environment the chat ran in, no longer the fleet's. */
const GONE = { id: 'camp-1', name: 'The camp', repo: REPO, gone: true };
const CHAT = chatOf('c1', { kind: 'environment', environment: GONE, cwd: '/work/Camp', running: false });

const noRead = () => Promise.reject(new Error('The test reads no folders'));

/** Chat's screen (chat-screen.tsx) on that chat open, on a phone its view, with the two pickers one at a time. */
function Screen({ environments, onPick }: { environments: FleetEnvironment[]; onPick: (pick: EnvPick) => void }) {
  const phone = usePhone();
  const pickers = usePickers(phone, true, CHAT.id);
  const button = useRef<HTMLButtonElement>(null);
  const picker = { form: 'modal', fleet: { read: true, environments }, readFolders: noRead } as const;
  return (
    <>
      <ShellKeys />
      <WholeChatList
        chats={[CHAT]}
        fleet={picker.fleet}
        open={phone ? null : CHAT.id}
        over={phone}
        onNewChat={pickers.openPicker}
        picker={
          pickers.modal ? (
            <EnvPickerSheet {...picker} pilot folders onPick={() => undefined} onClose={pickers.close} opener={(target) => target.closest('[data-testid="chats.list.new"]') !== null} testId="new" />
          ) : null
        }
      >
        <OpenedChat
          chat={CHAT}
          fleet={picker.fleet}
          composer={
            <Box home="feed" party={CLAUDE} off={NOWHERE}>
              <GoneBar environment={GONE} picking={pickers.goneShown} onPick={() => pickers.gonePicking(true)} button={button} />
            </Box>
          }
        />
        {pickers.goneShown && (
          <EnvPickerSheet
            {...picker}
            pilot={false}
            folders={false}
            repo={REPO}
            onPick={(pick) => {
              pickers.gonePicking(false);
              onPick(pick);
            }}
            onClose={() => pickers.gonePicking(false)}
            opener={(target) => button.current!.contains(target)}
            testId="gone"
          />
        )}
      </WholeChatList>
    </>
  );
}

/** The chat open on the fleet `environments`, by its parts. */
async function goneChat(...environments: FleetEnvironment[]) {
  const onPick = vi.fn<(pick: EnvPick) => void>();
  const screen = await mount(<Screen environments={environments} onPick={onPick} />);
  const composer = (name: string) => screen.getByTestId(`chat.composer.${name}`);
  return {
    screen,
    onPick,
    root: screen.getByTestId('chats'),
    bar: screen.getByTestId('chats.gone'),
    button: screen.getByTestId('chats.gone.pick'),
    line: screen.getByTestId('chats.gone.line'),
    box: composer('box'),
    field: composer('field'),
    send: composer('send'),
    newChat: screen.getByTestId('chats.list.new'),
    picker: pickerIn(screen, 'gone'),
    modal: pickerIn(screen, 'new'),
  };
}

test('has the bar over a composer disabled whole, its row and its head naming the environment it ran in', async () => {
  const { screen, bar, button, line, box, field, send } = await goneChat(environment('camp-2', { repo: REPO }));

  await expect.element(line).toHaveTextContent('The camp, this chat\'s environment, is gone.');
  await expect.element(button).toHaveTextContent('Pick an environment');
  await expect.element(button).toHaveClass('btn-primary');
  await expect.element(button).toHaveAttribute('aria-expanded', 'false');
  // The bar stands over the box, in the column, the box disabled whole.
  expect(boxOf(bar).bottom).toBeLessThanOrEqual(boxOf(box).top);
  await expect.element(box).toHaveClass('off');
  await expect.element(box).toHaveAttribute('aria-disabled', 'true');
  await expect.element(send).toBeDisabled();
  await expect.element(send).toHaveAttribute('title', 'Pick an environment first');
  await expect.element(field).toHaveAttribute('contenteditable', 'false');

  await expect.element(screen.getByTestId('chats.line.env')).toHaveTextContent('The camp');
  await expect.element(screen.getByTestId('chats.list.row.where')).toHaveAttribute('title', 'The camp · Camp');
  await expect.element(screen.getByTestId('chats.list.row.mark')).toHaveAttribute('title', 'Stopped');
});

test('its picker holds its repository’s environments alone, yours and the managed ones, with no Pilot row; a pick is the environment, taken at once whether it runs or not', async () => {
  const stopped = environment('camp-2', { name: 'North-camp', repo: REPO, status: 'stopped' });
  const { onPick, button, picker } = await goneChat(
    stopped,
    environment('store', { name: 'Store-camp', repo: REPO, managed_by: 'pilot' }),
    environment('lab', { name: 'Lab-camp', repo: 'example/Lab' }),
    environment('lab-store', { name: 'Lab-store-camp', repo: 'example/Lab', managed_by: 'pilot' }),
  );
  await button.click();
  await expect.element(picker.root).toHaveAttribute('role', 'dialog');
  await expect.element(button).toHaveAttribute('aria-expanded', 'true');
  await expect.element(picker.find).toHaveFocus();
  expect(picker.ids()).toEqual(['camp-2']);
  expect(picker.pilot.query()).toBeNull();

  // The managed ones of it behind the swap row, their count theirs alone.
  await expect.element(picker.count).toHaveTextContent('1');
  await picker.managed.click();
  await expect.element(picker.env('store')).toBeVisible();
  expect(picker.ids()).toEqual(['store']);
  await picker.back.click();
  await expect.element(picker.env('camp-2')).toBeVisible();

  // The find matches within those environments.
  await picker.find.fill('Lab-camp');
  await expect.element(picker.none).toHaveTextContent('No environment matches “Lab-camp”');
  await picker.find.fill('-camp');
  await expect.element(picker.env('store')).toBeVisible();
  expect(picker.ids()).toEqual(['camp-2', 'store']);
  await picker.find.fill('');

  // No folder screen, which would read its folders.
  expect(onPick).not.toHaveBeenCalled();
  await picker.env('camp-2').click();
  await expect.element(picker.root).not.toBeInTheDocument();
  expect(onPick.mock.calls).toEqual([[{ env: stopped }]]);
});

test('its picker says “No environment of <owner/Name>” where the repository has none left; Esc, its cross and its button again close it, the focus back on the button', async () => {
  // A window tall enough that the modal, centred in the column, leaves the bar's button in view.
  await page.viewport(1280, 1000);
  const { onPick, bar, button, picker } = await goneChat(environment('lab', { repo: 'example/Lab' }), environment('lab-store', { repo: 'example/Lab', managed_by: 'pilot' }));

  // One muted line, and no swap row.
  await button.click();
  await expect.element(picker.none).toHaveTextContent('No environment of example/Camp');
  expect(picker.ids()).toEqual([]);
  expect(picker.managed.query()).toBeNull();

  await userEvent.keyboard('{Escape}');
  await expect.element(picker.root).not.toBeInTheDocument();
  await expect.element(button).toHaveFocus();
  await expect.element(button).toHaveAttribute('aria-expanded', 'false');
  await expect.element(bar).toBeVisible();

  await button.click();
  await expect.element(picker.root).toBeVisible();
  await button.click();
  await expect.element(picker.root).not.toBeInTheDocument();
  await button.click();
  await picker.close.click();
  await expect.element(picker.root).not.toBeInTheDocument();
  await expect.element(bar).toBeVisible();
  expect(onPick).not.toHaveBeenCalled();
});

test('its picker and New chat’s modal stand one at a time, each one’s button closing the other', async () => {
  await page.viewport(1280, 1000);
  const { button, newChat, picker, modal } = await goneChat(environment('camp-2', { repo: REPO }));
  await button.click();
  await expect.element(picker.root).toBeVisible();
  await newChat.click();
  await expect.element(modal.root).toBeVisible();
  expect(picker.root.query()).toBeNull();
  await button.click();
  await expect.element(picker.root).toBeVisible();
  expect(modal.root.query()).toBeNull();
});

test('on a phone the bar stands over the composer at the view’s foot, and its picker is a view across the screen, with no shadow or cross, its arrow back at its head', async () => {
  await page.viewport(390, 844);
  const stopped = environment('camp-2', { repo: REPO, status: 'stopped' });
  const { onPick, root, bar, button, box, picker } = await goneChat(stopped, environment('lab', { repo: 'example/Lab' }));

  const [over, frame, screen] = [bar, box, root].map(boxOf);
  expect(over.bottom).toBeLessThanOrEqual(frame.top);
  expect(frame.top - over.bottom).toBeLessThan(16);
  expect(screen.bottom - frame.bottom).toBeLessThan(24);
  await expect.element(box).toHaveClass('off');

  await button.click();
  await expect.element(picker.root).toBeVisible();
  expect(boxOf(picker.root)).toEqual(screen);
  expect(getComputedStyle(picker.root.element()).boxShadow).toBe('none');
  await expect.element(picker.back).toBeVisible();
  expect(picker.close.query()).toBeNull();
  await expect.element(picker.title).toHaveTextContent('Environment');
  expect(picker.ids()).toEqual(['camp-2']);
  expect(picker.pilot.query()).toBeNull();

  // Its arrow closes it, and a pick does.
  await picker.back.click();
  await expect.element(picker.root).not.toBeInTheDocument();
  await button.click();
  await picker.env('camp-2').click();
  await expect.element(picker.root).not.toBeInTheDocument();
  expect(onPick.mock.calls).toEqual([[{ env: stopped }]]);
});
