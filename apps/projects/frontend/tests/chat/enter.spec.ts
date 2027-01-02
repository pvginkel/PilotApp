/**
 * What Enter does in the fields of the chats (D508), by the two switches on the shell's profile page: the chat of a project,
 * of a draft and of a new project by the one, and Chat's, a new chat's too, by the other, at once in every open page of the
 * browser. Every other field with a send keeps Ctrl+Enter. What each key does in the field, and the word of an input method,
 * are src/components/chat/chat-field.browser.test.tsx's, and the pick in Send's tooltip composer.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { ProfilePage } from '../support/page-objects/profile-page';

const QUESTION = '```question id=Q1\n```\n';

const [BY_ENTER, BY_CTRL] = ['Send (Enter)', 'Send (Ctrl+Enter)'];

test('the chats of a project, a draft and a new project go by the one switch and Chat’s by the other, at once in a page that is open; an answer to Pilot keeps Ctrl+Enter', { tag: ['@flow'] }, async ({
  page,
  people,
  projects,
  projectList,
  projectHead,
  chats,
  chat,
  definitionChat,
  chatScreen,
  timeline,
  controller,
  standaloneChats,
  around,
}) => {
  const me = await people.signIn();
  const project = await projects.makeWithSession({ name: makeUnique('Entered'), members: [me.handle!] });
  const question = await projects.place(project, { kind: 'question', title: 'Which stove?', text: QUESTION });
  const draft = await projects.makeDraft({ members: [me.handle!] });
  await timeline.open(project);
  await expect(chat.send).toHaveAttribute('title', BY_CTRL);

  // In another tab of the browser, where the person picks it.
  const other = await page.context().newPage();
  const profile = new ProfilePage(other);
  await other.goto('/profile');
  await profile.enterProject.click();
  await expect(chat.send).toHaveAttribute('title', BY_ENTER);
  const opened = await chats.opening(project);
  await chat.field.click();
  await page.keyboard.type('Which tent');
  await page.keyboard.press('Control+Enter');
  await page.keyboard.type('do we take?');
  const sent = chat.acted('send');
  await page.keyboard.press('Enter');
  await sent;
  await expect(chat.messageTexts).toHaveText(['Which tent\ndo we take?'], { useInnerText: true });
  await chat.expectWords('');
  await controller.finish(chats.store, await opened(), 'success', 'The dome.');

  // An answer's field as ever: Enter breaks its line.
  const { answerField } = timeline.item(question).block;
  await answerField.click();
  await page.keyboard.type('The gas one');
  await page.keyboard.press('Enter');
  await page.keyboard.type('or none');
  await expect(answerField).toHaveValue('The gas one\nor none');

  await projectHead.open(draft.id);
  await expect(definitionChat.send).toHaveAttribute('title', BY_ENTER);
  await projectList.newProject.click();
  await expect(page).toHaveURL('/projects/draft-new');
  await expect(definitionChat.send).toHaveAttribute('title', BY_ENTER);

  // Chat's own, a new one and one that is there.
  const env = makeUnique('env').toLowerCase();
  await controller.addEnvironment(env, 'example/Camp');
  const { chat: made, session } = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('And the pegs?'));
  await controller.finish(env, session, 'success', 'Twelve.');
  await chatScreen.open();
  await chatScreen.picker.pilot.click();
  await expect(chatScreen.chat.send).toHaveAttribute('title', BY_CTRL);
  await profile.enterChat.click();
  await profile.enterProject.click();
  await expect(chatScreen.chat.send).toHaveAttribute('title', BY_ENTER);
  await chatScreen.list.row(made.id).click();
  await expect(chatScreen.chat.messageTexts).toHaveText([made.title]);
  await expect(chatScreen.chat.send).toHaveAttribute('title', BY_ENTER);

  // And in this tab, whose app was out of sight while the person picked.
  await around.user.click();
  await around.profileItem.click();
  const here = new ProfilePage(page);
  await here.enterChat.click();
  await expect(here.enterChat).toHaveAttribute('aria-checked', 'false');
  await page.goBack();
  await expect(chatScreen.chat.send).toHaveAttribute('title', BY_CTRL);
  await projectList.open(project);
  await expect(chat.send).toHaveAttribute('title', BY_CTRL);
  await other.close();
});
