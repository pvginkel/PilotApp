/** One press at a time over this page and the apps' (presses.ts): what each page hears of the others. The lock of one page is pilot-ui's use-press.browser.test.tsx's. */

import { expect, onTestFinished, test } from 'vitest';
import { isAnySaving, joinPresses } from './presses';

function join() {
  const presses = joinPresses();
  onTestFinished(presses.leave);
  return presses;
}

test('A page hears of a press in any other, and not of its own', () => {
  const [shell, harbour, lighthouse] = [join(), join(), join()];
  const hear = () => [shell, harbour, lighthouse].map(({ elsewhere }) => elsewhere.read());
  const changes: boolean[] = [];
  lighthouse.elsewhere.onChange(() => changes.push(lighthouse.elsewhere.read()));
  expect(hear()).toEqual([false, false, false]);

  harbour.tell(true);
  expect(hear()).toEqual([true, false, true]);
  // Two at once, as where they were made while the word of the first was on its way.
  shell.tell(true);
  expect(hear()).toEqual([true, true, true]);
  harbour.tell(false);
  expect(hear()).toEqual([false, true, true]);
  shell.tell(false);
  expect(hear()).toEqual([false, false, false]);
  expect(changes).toEqual([true, false]);
});

test('A page that comes hears of what is under way, and one that goes takes its press along', () => {
  const harbour = join();
  harbour.tell(true);
  const lighthouse = join();
  expect(lighthouse.elsewhere.read()).toBe(true);
  harbour.leave();
  expect(lighthouse.elsewhere.read()).toBe(false);
});

test('A page is saving something by a press and by a write that no press made, which holds back no press elsewhere', () => {
  const [harbour, lighthouse] = [join(), join()];
  const saving = () => [harbour.isSaving(), lighthouse.isSaving(), isAnySaving()];
  expect(saving()).toEqual([false, false, false]);

  harbour.tellWrite(true);
  expect(saving()).toEqual([true, false, true]);
  expect(lighthouse.elsewhere.read()).toBe(false);
  // Beside one of a person's, whose end is not its own.
  harbour.tell(true);
  harbour.tell(false);
  expect(saving()).toEqual([true, false, true]);
  harbour.tellWrite(false);
  expect(saving()).toEqual([false, false, false]);

  lighthouse.tell(true);
  expect(saving()).toEqual([false, true, true]);
  lighthouse.leave();
  expect(isAnySaving()).toBe(false);
});
