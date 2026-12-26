/**
 * The environment picker's folder screen (F176.6 to F176.8, F176.11), New chat's: its head and
 * KubeCoder's line over the folders by the cwd rule, the two skeleton rows that stand for the read, a
 * read that fails, the keys and its arrow back, on a phone too. The read is a call of the test's; that it
 * is the server's, and that a pick starts nothing until its folder is pressed, are
 * tests/chats/folders.spec.ts's, and what a pick puts under "New chat"
 * `chat-screen-line.browser.test.tsx`'s.
 */

import { expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import type { FoldersRead } from '@/hooks/use-folder-pick';
import type { FleetEnvironment } from '@/lib/fleet';
import { cssColour } from '@/testing/colours';
import { ModalPicker, PagePicker, pickerIn } from '@/testing/env-picker';
import { environment } from '@/testing/fleet';
import { held } from '@/testing/held';
import { mount } from '@/testing/mount';

/** A read of an environment's folders that answers with these, each time. */
const reads = (...folders: string[]) => vi.fn<(env: FleetEnvironment) => Promise<FoldersRead>>(() => Promise.resolve({ folders }));
/** One that answers with these once `land` lets it. */
function heldRead(...folders: string[]) {
  const read = held();
  const answer = read.promise.then((): FoldersRead => ({ folders }));
  return {
    readFolders: () => answer,
    land: async () => {
      read.resolve();
      await answer;
    },
  };
}

test('a pick reads the environment’s folders and shows them by the cwd rule under its name; a press picks one', async () => {
  const camp = environment('camp', { name: 'The-Camp' });
  const [readFolders, onPick] = [reads('/work/Example', '/work/Example/bot', '/opt/tools'), vi.fn()];
  const picker = pickerIn(await mount(<PagePicker environments={[environment('lab'), camp]} readFolders={readFolders} onPick={onPick} />));
  await picker.env('camp').click();

  // The head the arrow back and the environment's name, its id the tooltip; KubeCoder's line.
  await expect.element(picker.title).toHaveTextContent('The-Camp');
  await expect.element(picker.title).toHaveAttribute('title', 'camp');
  await expect.element(picker.title).not.toHaveClass('mono');
  await expect.element(picker.back).toHaveAttribute('aria-label', 'Back to the environments');
  await expect.element(picker.folders.css('.ep-cwd-line')).toHaveTextContent('Pick the folder to launch in');
  await expect.element(picker.find).not.toBeVisible();
  await expect.element(picker.folderList).toHaveFocus();

  // Each by the cwd rule in mono, its full path the tooltip; a press highlights none.
  await expect.element(picker.folderRows).toHaveLength(3);
  expect(picker.folderRows.elements().map((row) => [row.textContent, row.getAttribute('title')])).toEqual([
    ['Example', '/work/Example'],
    ['Example/bot', '/work/Example/bot'],
    ['/opt/tools', '/opt/tools'],
  ]);
  await expect.element(picker.folderRows.first().css('.ep-name')).toHaveClass('mono');
  expect(picker.highlighted.query()).toBeNull();
  expect(readFolders.mock.calls).toEqual([[camp]]);
  expect(onPick).not.toHaveBeenCalled();

  await picker.folder('/work/Example/bot').click();
  expect(onPick.mock.calls).toEqual([[{ env: camp, folder: '/work/Example/bot' }]]);
});

test('an environment with no name titles its folder screen by its id in mono', async () => {
  const picker = pickerIn(await mount(<PagePicker environments={[environment('camp-1', { name: null, status: 'stopped' })]} readFolders={heldRead().readFolders} />));
  await picker.env('camp-1').click();
  await expect.element(picker.skeleton).toHaveLength(2);
  await expect.element(picker.title).toHaveTextContent('camp-1');
  await expect.element(picker.title).toHaveClass('mono');
});

test('two skeleton rows, pulsing under reduced motion, stand for the read alone, then the folders; nothing is picked', async () => {
  const { readFolders, land } = heldRead('/work/Example', '/work/ExampleSpecs');
  const onPick = vi.fn();
  const picker = pickerIn(await mount(<PagePicker environments={[environment('camp', { status: 'stopped' })]} readFolders={readFolders} onPick={onPick} />));
  await picker.env('camp').click();

  // Each row's icon and bar fade in and out; no words of the environment's status.
  await expect.element(picker.skeleton).toHaveLength(2);
  await expect.element(picker.folderList).toHaveAttribute('aria-busy', 'true');
  const bars = picker.skeleton.css('.animate-pulse').elements();
  expect(bars).toHaveLength(4);
  for (const bar of bars) {
    expect(getComputedStyle(bar).animationName).toBe('pulse');
    const opacity = () => getComputedStyle(bar).opacity;
    const first = opacity();
    await expect.poll(opacity).not.toBe(first);
  }
  await expect.element(picker.folders).toHaveTextContent('Pick the folder to launch in');

  await land();
  await expect.element(picker.folderRows).toHaveLength(2);
  expect(picker.folderRows.elements().map((row) => row.textContent)).toEqual(['Example', 'ExampleSpecs']);
  expect(picker.skeleton.query()).toBeNull();
  await expect.element(picker.folderList).toHaveAttribute('aria-busy', 'false');
  expect(onPick).not.toHaveBeenCalled();
});

test('a read under way is dropped on the way back to the list: what it answers picks nothing', async () => {
  // One folder, which on the screen would be the pick at once.
  const { readFolders, land } = heldRead('/work/Example');
  const onPick = vi.fn();
  const picker = pickerIn(await mount(<PagePicker environments={[environment('camp')]} readFolders={readFolders} onPick={onPick} />));
  await picker.env('camp').click();
  await expect.element(picker.skeleton).toHaveLength(2);
  await picker.back.click();
  await expect.element(picker.title).toHaveTextContent('Environment');
  await expect.element(picker.find).toHaveFocus();

  await land();
  await expect.element(picker.env('camp')).toBeVisible();
  expect(picker.folders.query()).toBeNull();
  expect(onPick).not.toHaveBeenCalled();
});

test('a read that fails says its reason in one line, with no Retry; the arrow back and a pick again read it again', async () => {
  const answers: FoldersRead[] = [
    { reason: 'environment \'camp\' not found', detail: null },
    { folders: ['/work/Example', '/work/ExampleSpecs'] },
  ];
  const readFolders = vi.fn(() => Promise.resolve(answers.shift()!));
  const onPick = vi.fn();
  const picker = pickerIn(await mount(<PagePicker environments={[environment('camp', { status: 'stopped' })]} readFolders={readFolders} onPick={onPick} />));

  await picker.env('camp').click();
  await expect.element(picker.failed).toHaveTextContent('Failed: environment \'camp\' not found');
  expect(getComputedStyle(picker.failed.element()).color).toBe(cssColour('hsl(var(--destructive-text))'));
  await expect.element(picker.failed.css('svg.icon')).toHaveLength(1);
  expect(picker.skeleton.query()).toBeNull();
  expect(picker.folders.getByRole('button').query()).toBeNull();
  expect(picker.folderRows.query()).toBeNull();
  expect(readFolders).toHaveBeenCalledOnce();

  await picker.back.click();
  await expect.element(picker.title).toHaveTextContent('Environment');
  await expect.element(picker.find).toHaveFocus();
  await picker.env('camp').click();
  await expect.element(picker.folderRows).toHaveLength(2);
  expect(picker.folderRows.elements().map((row) => row.textContent)).toEqual(['Example', 'ExampleSpecs']);
  expect(picker.failed.query()).toBeNull();
  expect(readFolders).toHaveBeenCalledTimes(2);
  expect(onPick).not.toHaveBeenCalled();
});

test('its keys: Enter’s pick highlights the first folder once they show, ↓ ↑ and Enter pick, Esc goes back', async () => {
  const camp = environment('camp-1');
  const onPick = vi.fn();
  const screen = await mount(
    <ModalPicker environments={[camp, environment('camp-2')]} readFolders={reads('/work/Example', '/work/ExampleSpecs', '/work/Other')} onPick={onPick} />,
  );
  const picker = pickerIn(screen);
  await screen.getByTestId('opener').click();
  await userEvent.keyboard('camp-1');
  await expect.element(picker.highlighted).toHaveAttribute('data-env-id', 'camp-1');
  await userEvent.keyboard('{Enter}');
  await expect.element(picker.highlighted).toHaveTextContent('Example');
  await userEvent.keyboard('{ArrowDown}{ArrowDown}');
  await expect.element(picker.highlighted).toHaveTextContent('Other');
  await userEvent.keyboard('{ArrowUp}');
  await expect.element(picker.highlighted).toHaveTextContent('ExampleSpecs');

  // Esc goes back to the list as it was left, the modal open.
  await userEvent.keyboard('{Escape}');
  await expect.element(picker.title).toHaveTextContent('Environment');
  await expect.element(picker.root).toBeVisible();
  await expect.element(picker.find).toHaveFocus();
  await expect.element(picker.find).toHaveValue('camp-1');
  expect(onPick).not.toHaveBeenCalled();

  await userEvent.keyboard('{Enter}');
  await expect.element(picker.highlighted).toHaveTextContent('Example');
  await userEvent.keyboard('{ArrowDown}{Enter}');
  await expect.element(picker.root).not.toBeInTheDocument();
  expect(onPick.mock.calls).toEqual([[{ env: camp, folder: '/work/ExampleSpecs' }]]);
});

test('on a phone the arrow goes back a level, the picker staying open, and a folder’s pick closes it', async () => {
  await page.viewport(390, 844);
  const camp = environment('camp', { status: 'stopped' });
  const onPick = vi.fn();
  const screen = await mount(<ModalPicker environments={[camp]} readFolders={reads('/work/Example', '/work/ExampleSpecs')} onPick={onPick} />);
  const picker = pickerIn(screen);
  await screen.getByTestId('opener').click();
  await picker.env('camp').click();
  await expect.element(picker.folderRows).toHaveLength(2);
  await expect.element(picker.back).toHaveAttribute('aria-label', 'Back to the environments');
  await picker.back.click();
  await expect.element(picker.title).toHaveTextContent('Environment');
  await expect.element(picker.root).toBeVisible();
  expect(onPick).not.toHaveBeenCalled();

  await picker.env('camp').click();
  await picker.folder('/work/ExampleSpecs').click();
  await expect.element(picker.root).not.toBeInTheDocument();
  expect(onPick.mock.calls).toEqual([[{ env: camp, folder: '/work/ExampleSpecs' }]]);
});
