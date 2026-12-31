/** What the shell is told of what an app wants of its page, as the app's parts say it (wants.ts). */

import { expect, test, vi } from 'vitest';
import type { AllWants } from './words';
import { wantsBy } from './wants';

/** What an app says, and what the shell was told of it by the end of each go. */
function anApp() {
  const told: AllWants[] = [];
  const { want, dialogOpen, pressedBeside } = wantsBy((all) => told.push(all));
  const go = () => Promise.resolve();
  return { want, dialogOpen, pressedBeside, told, go };
}

test('Each thing that an app wants stays until it says something else of that, and the shell is told all of it', async () => {
  const { want, told, go } = anApp();
  want({ title: 'Ship 7', navigation: false });
  await go();
  want({ homeBar: true });
  await go();
  want({ title: undefined, navigation: true });
  await go();
  expect(told).toEqual([
    { title: 'Ship 7', navigation: false, dialog: false },
    { title: 'Ship 7', navigation: false, homeBar: true, dialog: false },
    { title: undefined, navigation: true, homeBar: true, dialog: false },
  ]);
});

test('What changes in one go is told once, as where one screen takes the place of another', async () => {
  const { want, dialogOpen, told, go } = anApp();
  want({ navigation: false });
  await go();
  want({ navigation: true });
  want({ navigation: false });
  dialogOpen(vi.fn());
  await go();
  expect(told).toEqual([
    { navigation: false, dialog: false },
    { navigation: false, dialog: true },
  ]);
});

test('A dialog is open until the last one is closed, however often one says so, and a press beside goes to the one opened last', async () => {
  const { dialogOpen, pressedBeside, told, go } = anApp();
  const [first, second] = [vi.fn(), vi.fn()];
  const closeFirst = dialogOpen(first);
  const closeSecond = dialogOpen(second);
  await go();
  pressedBeside();
  expect([first.mock.calls.length, second.mock.calls.length]).toEqual([0, 1]);

  closeSecond();
  closeSecond();
  await go();
  pressedBeside();
  expect([first.mock.calls.length, second.mock.calls.length]).toEqual([1, 1]);

  closeFirst();
  await go();
  // One that was on its way as the dialog closed.
  pressedBeside();
  expect(told.map(({ dialog }) => dialog)).toEqual([true, true, false]);
  expect([first.mock.calls.length, second.mock.calls.length]).toEqual([1, 1]);
});
