/**
 * What Enter does in a chat (enter.ts, enter-switches.tsx): what the browser keeps of it, by which an app's chats go,
 * and the profile page's two rows, each of which says what the keys do there now. That it is there after a reload is
 * tests/people/profile.spec.ts's, and what the list of keys says of it src/components/shell/keys-list.browser.test.tsx's.
 */

import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { ENTER_CHATS } from '@/exceptions/enter';
import { EnterSwitches } from '@/exceptions/enter-switches';

/** The entry's name and what is in it are what the apps read: a change of either is one of theirs too. */
const kept = () => JSON.parse(localStorage.getItem('pilot.enter-sends') ?? 'null') as unknown;

const AT_THE_START = 'In this browser Enter breaks the line and Ctrl+Enter sends, Cmd+Enter on a Mac.';
const SWITCHED_OVER = 'In this browser Enter sends and Ctrl+Enter breaks the line, Cmd+Enter on a Mac.';

async function rows() {
  const screen = await render(
    <dl className="profile-fields">
      <EnterSwitches />
    </dl>,
  );
  return {
    heads: page.elementLocator(screen.container).css('dt'),
    project: screen.getByRole('switch', { name: 'Enter sends in the chat of a project or a draft', exact: true }),
    projectNote: screen.getByTestId('profile.enter.project.note'),
    chat: screen.getByRole('switch', { name: 'Enter sends in Chat', exact: true }),
    chatNote: screen.getByTestId('profile.enter.chat.note'),
  };
}

test('there is one for the chat of a project or a draft and one for Chat, and at the start Enter breaks the line in both', async () => {
  const { heads, project, projectNote, chat, chatNote } = await rows();
  expect(textsOf(heads)).toEqual(['Enter in the chat of a project or a draft', 'Enter in Chat']);
  for (const each of [project, chat]) {
    await expect.element(each).toHaveTextContent('Enter sends');
    await expect.element(each).toHaveAttribute('aria-checked', 'false');
  }
  for (const note of [projectNote, chatNote]) await expect.element(note).toHaveTextContent(AT_THE_START);
  expect(kept()).toBeNull();
});

test('each is switched over by itself, says so, and is kept in the entry that the apps read', async () => {
  const { project, projectNote, chat, chatNote } = await rows();
  await project.click();
  await expect.element(project).toHaveAttribute('aria-checked', 'true');
  await expect.element(projectNote).toHaveTextContent(SWITCHED_OVER);
  await expect.element(chat).toHaveAttribute('aria-checked', 'false');
  await expect.element(chatNote).toHaveTextContent(AT_THE_START);
  expect(kept()).toEqual({ project: true, chat: false });

  await chat.click();
  await expect.element(chatNote).toHaveTextContent(SWITCHED_OVER);
  expect(kept()).toEqual({ project: true, chat: true });

  await project.click();
  await expect.element(project).toHaveAttribute('aria-checked', 'false');
  await expect.element(projectNote).toHaveTextContent(AT_THE_START);
  expect(kept()).toEqual({ project: false, chat: true });
  expect(Object.keys(localStorage)).toEqual(['pilot.enter-sends']);
});

test('what is missing in the entry is as at the start', () => {
  const [project, chat] = ENTER_CHATS;
  localStorage.setItem('pilot.enter-sends', JSON.stringify({ chat: true }));
  expect([project.sends.read(), chat.sends.read()]).toEqual([false, true]);
});

test('a pick in another tab of the browser shows here, and stays as one is made here', async () => {
  const { project, chat } = await rows();
  // Another page of the origin's, of whose writes the browser tells this one.
  const other = document.body.appendChild(document.createElement('iframe')).contentWindow!;
  other.localStorage.setItem('pilot.enter-sends', JSON.stringify({ project: false, chat: true }));
  await expect.element(chat).toHaveAttribute('aria-checked', 'true');

  await project.click();
  expect(kept()).toEqual({ project: true, chat: true });
});

test('nothing moves on a phone as one is switched over', async () => {
  await page.viewport(390, 844);
  const { project, projectNote, chat } = await rows();
  const places = () => [project, projectNote, chat].map(boxOf);
  const before = places();
  await project.click();
  await expect.element(projectNote).toHaveTextContent(SWITCHED_OVER);
  expect(places()).toEqual(before);
});
