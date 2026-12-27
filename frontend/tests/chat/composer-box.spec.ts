/**
 * The composer's box (F44.2; the ruling "One box") in a draft's definition chat and over a new
 * project's first message, as in the project's chat: over the empty field "At your service" and
 * Pilot's mark in salute, in the placeholder's colour, the field keeping "At your service" as its
 * placeholder, unseen, and "Message Pilot" as its name for a screen reader; at the foot's right the
 * brain's model and effort as deployed, "Opus · Extra". The box itself, its parts' places and its
 * states, is src/components/chat/composer.browser.test.tsx's, and what it keeps, the keys, Send and
 * Stop, the words kept, composer.spec.ts's.
 */

import type { Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { cssColour } from '../support/contrast';
import { waitForUiState } from '../support/helpers';
import type { ChatPage } from '../support/page-objects/chat-page';

const HINT = 'At your service';
const RUNS_ON = 'Opus · Extra';
/** The salute's arm, its hand at the cap: the path Pilot's mark at rest draws as its shoulders. */
const SALUTE_ARM = 'M20 21v-2a4 4 0 0 0-4-4h-6l-6-4 3-4H4.5l-3 5 4.5 5v4';

/** The hint over the empty field and the field's own placeholder unseen, its name Pilot's: the same in each use. */
async function expectHint(page: Page, chat: ChatPage) {
  await expect(chat.hint).toHaveText(HINT);
  await expect(chat.hint).toBeVisible();
  await expect(chat.hint.locator('svg path').last()).toHaveAttribute('d', SALUTE_ARM);
  await expect(chat.hint).toHaveCSS('color', await cssColour(page, 'hsl(var(--muted-foreground))'));
  await expect(chat.field).toHaveAccessibleName('Message Pilot');
  await expect(chat.field).toHaveAttribute('aria-placeholder', HINT);
  expect(await chat.field.evaluate((field) => getComputedStyle(field, '::before').content)).toBe('none');
}

test.describe('The composer’s box', () => {
  test('is a draft’s definition chat’s and a new project’s too: the hint over the empty field, the brain’s model and effort at the foot’s right', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    projectList,
    definitionChat,
  }) => {
    const me = await people.signIn();
    await page.goto('/');
    await waitForUiState(page, 'projects.list', 'ready');
    await projectList.newProject.click();
    await expect(page).toHaveURL('/projects/draft-new');
    await expectHint(page, definitionChat);
    await expect(definitionChat.runsOn).toHaveText(RUNS_ON);

    const { id } = await projects.makeDraft({ members: [me.handle!] });
    const read = definitionChat.read();
    await projectList.open(id);
    await read;
    await expectHint(page, definitionChat);
    await expect(definitionChat.runsOn).toHaveText(RUNS_ON);
    await definitionChat.field.fill('A week by the lake.');
    await expect(definitionChat.hint).toBeHidden();
  });
});
