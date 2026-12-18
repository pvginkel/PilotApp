/**
 * The composer's box (F44.2; the ruling "One box"): the field over a foot inside one border, the box
 * taking the field's frame and its focus ring; at the foot's right the model and effort the chat
 * runs on, plain muted text, "Opus · Extra", neither bold, and 8 px clear of them Send, 30 px, or
 * Stop in its place; nothing at the foot's left. Over the empty field "At your service" and Pilot's
 * mark in salute, the icon at the text's size, in the placeholder's place, font and colour, a press
 * on it reaching the field; the field keeping "At your service" as its placeholder, unseen, and
 * "Message Pilot" as its name for a screen reader. The project's chat, a draft's definition chat and
 * a new project's first message alike, their model and effort the brain's as deployed until a chat
 * opens, then the open chat's (composer.spec.ts has what the box keeps: the growing field, the keys,
 * Send and Stop, the words kept).
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { cssColour } from '../support/contrast';
import { makeUnique, waitForUiState } from '../support/helpers';
import type { ChatPage } from '../support/page-objects/chat-page';

const HINT = 'At your service';
const RUNS_ON = 'Opus · Extra';
/** The salute's arm, its hand at the cap: the path Pilot's mark at rest draws as its shoulders. */
const SALUTE_ARM = 'M20 21v-2a4 4 0 0 0-4-4h-6l-6-4 3-4H4.5l-3 5 4.5 5v4';

const boxOf = async (locator: Locator) => (await locator.boundingBox())!;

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
  test('holds the field over a foot inside one border, its frame and focus ring the box’s; at the foot’s right the model and effort in muted text, neither bold, then Send, 30 px, 8 px clear of them; nothing at its left', async ({
    page,
    people,
    projects,
    timeline,
    chat,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Box'), members: [me.handle!] });
    const read = chat.read();
    await timeline.open(project);
    await read;

    await expect(chat.box).toHaveCSS('border-top-width', '1px');
    await expect(chat.box).toHaveCSS('border-top-color', await cssColour(page, 'hsl(var(--input))'));
    await expect(chat.field).toHaveCSS('outline-style', 'none');
    await expect(chat.runsOn).toHaveText(RUNS_ON);
    await expect(chat.runsOn).toHaveAttribute('title', 'The model and effort of your next message');
    await expect(chat.runsOn).toHaveCSS('color', await cssColour(page, 'hsl(var(--muted-foreground))'));
    await expect(chat.runsOn).toHaveCSS('font-weight', '400');

    const [box, field, run, send] = await Promise.all([chat.box, chat.field, chat.runsOn, chat.send].map(boxOf));
    // The field across the box's top, the foot under it.
    expect(field.x).toBeCloseTo(box.x + 1, 0);
    expect(field.width).toBeCloseTo(box.width - 2, 0);
    expect(field.y).toBeCloseTo(box.y + 1, 0);
    expect(send.y).toBeGreaterThanOrEqual(field.y + field.height - 1);
    // Send inside the border at the foot's right, the model and effort 8 px before it.
    expect(send.width).toBeCloseTo(30, 0);
    expect(send.height).toBeCloseTo(30, 0);
    expect(send.x + send.width).toBeCloseTo(box.x + box.width - 1 - 6, 0);
    expect(send.y + send.height).toBeCloseTo(box.y + box.height - 1 - 6, 0);
    expect(send.x - (run.x + run.width)).toBeCloseTo(8, 0);
    // Nothing at the foot's left: the model and effort are its first and only words.
    await expect(chat.foot.locator(':scope > *')).toHaveCount(2);

    // The focus in the field rings the box.
    await chat.field.focus();
    await expect(chat.box).toHaveCSS('border-top-color', await cssColour(page, 'hsl(var(--ring))'));
    await expect(chat.box).not.toHaveCSS('box-shadow', 'none');
    await expect(chat.field).toHaveCSS('box-shadow', 'none');
  });

  test('stands “At your service” and Pilot’s salute over the empty field in its placeholder’s place, at the text’s size, a press on it reaching the field; the words typed take it away and an empty field brings it back', async ({
    page,
    people,
    projects,
    timeline,
    chat,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Hint'), members: [me.handle!] });
    const read = chat.read();
    await timeline.open(project);
    await read;

    await expectHint(page, chat);
    const [field, hint, salute] = await Promise.all([chat.field, chat.hint, chat.hint.locator('svg')].map(boxOf));
    const style = await chat.field.evaluate((each) => {
      const computed = getComputedStyle(each);
      return { size: parseFloat(computed.fontSize), padding: parseFloat(computed.paddingLeft), top: parseFloat(computed.borderTopWidth) };
    });
    // Where the field's first line of text stands, in its font.
    expect(hint.x).toBeCloseTo(field.x + style.padding, 0);
    expect(hint.y).toBeCloseTo(field.y + style.top, 0);
    await expect(chat.hint).toHaveCSS('font-size', `${style.size}px`);
    expect(salute.width).toBeCloseTo(style.size, 0);
    expect(salute.height).toBeCloseTo(style.size, 0);

    // A press on the hint is the field's.
    await chat.field.blur();
    await page.mouse.click(hint.x + hint.width / 2, hint.y + hint.height / 2);
    await expect(chat.field).toBeFocused();

    await page.keyboard.type('Which tent?');
    await expect(chat.hint).toBeHidden();
    await chat.field.fill('');
    await expect(chat.hint).toBeVisible();
  });

  test('puts Stop in Send’s place at the foot’s right, 30 px, while Pilot answers, the foot naming the open chat’s model and effort', async ({
    people,
    projects,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Stop in the foot'), members: [me.handle!] });
    const read = chat.read();
    await timeline.open(project);
    await read;

    await chats.start(project, 'Survey the campsites.');
    await expect(chat.stop).toBeVisible();
    await expect(chat.runsOn).toHaveText(RUNS_ON);
    const [box, run, stop] = await Promise.all([chat.box, chat.runsOn, chat.stop].map(boxOf));
    expect(stop.width).toBeCloseTo(30, 0);
    expect(stop.height).toBeCloseTo(30, 0);
    expect(stop.x + stop.width).toBeCloseTo(box.x + box.width - 1 - 6, 0);
    expect(stop.x - (run.x + run.width)).toBeCloseTo(8, 0);
  });

  test('is a draft’s definition chat’s and a new project’s too: the hint over the empty field, the brain’s model and effort at the foot’s right', async ({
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
