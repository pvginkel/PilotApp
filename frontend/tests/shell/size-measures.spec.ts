/**
 * Every measure written back under the UI's size: a box's, a pointer's or the window's, read in the
 * window's pixels and set as a length or a scroll position in the page's (`cssPx`, zoom.ts). At a
 * step other than 100 %, off a phone and on one, a divider follows the pointer, the side panel's
 * and Chat's list's; the lists' widest width is half the window, and follows a pick of the step,
 * which fires no `resize`; the panel's head stands lined up with the project's; a row's menu stands
 * at a right-click's point, under its row by a key and at its right end on a phone, and a question
 * under its verb, its pointer at the verb's middle; a jump puts an item's top where it puts it at
 * 100 %; the drawn bar's thumb moves the timeline as far as the pointer moves it, and the wheel
 * over the bar scrolls the timeline as the wheel over the timeline does.
 */

import type { Locator, Page } from '@playwright/test';
import type { Controller } from '../support/controller';
import { askOf } from '../support/ask';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { ITEM_MARGIN } from '../support/landing';
import type { Projects } from '../support/projects';
import { DrawnBar } from '../support/scroll-bar';

const STEPS = [29 / 30, 1, 31 / 30, 32 / 30, 33 / 30];
const WINDOW = { width: 1600, height: 800 };
const PHONE = { width: 390, height: 844 };

const DECISION = 'Which tent for the trip?\n\n```decision id=D1\noptions:\n  - Dome: up in five minutes\n  - Tunnel\n```\n';
const NOTICE = 'A notice that takes\n\na few lines\n\nof the timeline.\n';

/** Opens every page of the test at `step`, from 0, kept in the browser as a pick keeps it before each load. */
const atStep = (page: Page, step: number) =>
  page.addInitScript(
    (size) => localStorage.setItem('pilot', JSON.stringify({ ...JSON.parse(localStorage.getItem('pilot') ?? '{}'), size })),
    step,
  );

/** A project whose decision stands first, with enough notices after it that a jump to it scrolls the timeline. */
async function longProject(projects: Projects, member: string): Promise<{ id: string; decision: string }> {
  const id = await projects.makeWithSession({ name: makeUnique('Size'), members: [member] });
  const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
  for (let index = 0; index < 8; index += 1) {
    await projects.place(id, { kind: 'notice', title: `Notice ${index + 1}`, text: NOTICE });
  }
  return { id, decision };
}

/** An environment of yours whose id sorts first, so that its row stands at the top of the popup's list. */
async function topEnvironment(controller: Controller): Promise<string> {
  const id = makeUnique('env-0').toLowerCase();
  await controller.addEnvironment(id, 'example/Example', { name: id, status: 'running', managedBy: null });
  return id;
}

const box = async (locator: Locator) => (await locator.boundingBox())!;

/** A place within the pixel a layout snaps it to. */
const near = (received: number, expected: number) => expect(Math.abs(received - expected)).toBeLessThanOrEqual(1);

/** Presses a drag line at its middle and moves it `by` pixels across: the line stays under the pointer. */
async function dragUnderThePointer(page: Page, line: Locator, by: number): Promise<void> {
  const at = await box(line);
  const [x, y] = [at.x + at.width / 2, at.y + at.height / 2];
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + by, y, { steps: 4 });
  const moved = await box(line);
  near(moved.x + moved.width / 2, x + by);
  await page.mouse.up();
}

test.describe('Under the UI’s size, off a phone', () => {
  test.use({ viewport: WINDOW });

  test('at 110 % the side panel’s divider and Chat’s list’s follow the pointer, the panel’s head lined up with the project’s; the lists’ widest is half the window, and follows a pick of the step', async ({
    page,
    people,
    projects,
    timeline,
    projectHead,
    panel,
    chatScreen,
    shell,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Size'), members: [me.handle!] });
    await atStep(page, 4);

    await timeline.open(id);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '420');
    expect((await box(panel.root)).width).toBeCloseTo(420 * STEPS[4], 0);
    const [head, panelHead] = await Promise.all([projectHead.root, panel.head].map(box));
    expect(panelHead.y).toBeCloseTo(head.y, 0);
    expect(panelHead.height).toBeCloseTo(head.height, 0);
    // 60 px of the window are 55 of the page's at 110 %.
    await dragUnderThePointer(page, panel.divider, -60);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '475');

    await chatScreen.open();
    const { divider } = chatScreen.list;
    await expect(divider).toHaveAttribute('aria-valuenow', '300');
    await expect(divider).toHaveAttribute('aria-valuemax', String(Math.floor(WINDOW.width / STEPS[4] / 2)));
    await dragUnderThePointer(page, divider, 60);
    await expect(divider).toHaveAttribute('aria-valuenow', '355');
    expect(await chatScreen.list.width()).toBeCloseTo(355 * STEPS[4], 0);

    // A pick of the step fires no resize, and the widest follows it.
    await shell.user.click();
    await shell.size.focus();
    for (let press = 0; press < 4; press += 1) await page.keyboard.press('ArrowLeft');
    await expect(shell.size).toHaveAttribute('aria-valuetext', '97%');
    await shell.user.click();
    await expect(shell.profileMenu).toBeHidden();
    await expect(divider).toHaveAttribute('aria-valuemax', String(Math.floor(WINDOW.width / STEPS[0] / 2)));
    await chatScreen.list.drag(1000);
    await expect(divider).toHaveAttribute('aria-valuenow', String(Math.floor(WINDOW.width / STEPS[0] / 2)));
    near(await chatScreen.list.width(), WINDOW.width / 2);
  });

  test('at 110 % a row’s menu stands at a right-click’s point and under its row by a key, and its question under the verb, its pointer at the verb’s middle', async ({
    page,
    people,
    controller,
    chatScreen,
  }) => {
    await people.signIn();
    const id = await topEnvironment(controller);
    await atStep(page, 4);
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const row = popup.env(id);
    await expect(row).toBeVisible();
    await row.scrollIntoViewIfNeeded();

    const at = await box(row);
    const point = { x: at.x + 60, y: at.y + 10 };
    await page.mouse.click(point.x, point.y, { button: 'right' });
    await expect(popup.menu).toBeVisible();
    // The pointer's event stands at the whole pixel.
    const pointed = await box(popup.menu);
    near(pointed.x, point.x);
    near(pointed.y, point.y);
    await page.keyboard.press('Escape');
    await expect(popup.menu).toHaveCount(0);

    // Shift+F10 on its Stop: under the row, 40 px of the page's from its left.
    await page.keyboard.press('Shift');
    await popup.button(id, 'stop').focus();
    await page.keyboard.press('Shift+F10');
    await expect(popup.menu).toBeVisible();
    const [under, keyed] = await Promise.all([row, popup.menu].map(box));
    near(keyed.x, under.x + 40 * STEPS[4]);
    near(keyed.y, under.y + under.height);

    // The question 9 px of the page's under its verb, its pointer at the verb's middle.
    const ask = askOf(page, 'chats.envs.popup.env.menu.restart.ask');
    await popup.menuItem('restart').click();
    await expect(ask.root).toBeVisible();
    const [verb, pop] = await Promise.all([popup.menuItem('restart'), ask.root].map(box));
    near(pop.y, verb.y + verb.height + 9 * STEPS[4]);
    const arrow = await ask.root.evaluate((element) => parseFloat(getComputedStyle(element).getPropertyValue('--arrow-x')));
    near(pop.x + arrow * STEPS[4], verb.x + verb.width / 2);
    await ask.cancel.click();
    await expect(ask.root).toHaveCount(0);
  });

  test('at 110 % a jump puts an item’s top where it does at 100 %; the drawn bar’s thumb moves the timeline as far as the pointer moves it, and the wheel over the bar scrolls it as over the timeline', async ({
    page,
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const { id, decision } = await longProject(projects, me.handle!);
    await atStep(page, 4);

    await timeline.openAt(id, decision);
    await expect.poll(() => timeline.topOf(timeline.item(decision).root)).toBe(Math.round(ITEM_MARGIN * STEPS[4]));

    const bar = new DrawnBar(page, timeline.root, 'timeline.scrollbar');
    await timeline.root.hover();
    await expect(bar.thumb).toBeVisible();
    const ratio = await bar.ratio();
    const from = await timeline.scrollTop();
    await bar.drag(page, 60);
    await expect.poll(() => timeline.scrollTop()).toBeCloseTo(from + 60 * ratio, -0.5);

    const before = await timeline.scrollTop();
    const track = await box(bar.root);
    await page.mouse.move(track.x + track.width / 2, track.y + track.height / 2);
    await page.mouse.wheel(0, -120);
    await expect.poll(() => timeline.scrollTop()).toBeCloseTo(before - 120 / STEPS[4], 0);
  });
});

test.describe('Under the UI’s size, on a phone', () => {
  test.use({ viewport: PHONE });

  test('at 107 % a jump puts an item’s top where it does at 100 %, and a row’s menu stands under the row at its right end', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chatScreen,
  }) => {
    const me = await people.signIn();
    const { id, decision } = await longProject(projects, me.handle!);
    const env = await topEnvironment(controller);
    await atStep(page, 3);

    // The scroll stands at a whole pixel of the window's, 85⅓ of them at 107 %.
    await timeline.openAt(id, decision);
    await expect.poll(async () => Math.abs((await timeline.topOf(timeline.item(decision).root)) - ITEM_MARGIN * STEPS[3])).toBeLessThanOrEqual(1);

    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    await expect(popup.env(env)).toBeVisible();
    await popup.env(env).getByTestId('chats.envs.popup.env.name').click();
    await expect(popup.menu).toBeVisible();
    const [row, menu] = await Promise.all([popup.env(env), popup.menu].map(box));
    near(menu.x + menu.width, Math.min(row.x + row.width, PHONE.width - 8 * STEPS[3]));
    near(menu.y, row.y + row.height + 4 * STEPS[3]);
  });
});
