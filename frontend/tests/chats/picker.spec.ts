/**
 * A new chat's page and the environment picker's lists (F176, F179.2): `#chat/new`, where Chat's tab
 * enters in a browser that has opened no chat, holds "New chat" over the line a pick puts under it and
 * the picker's page form in its column, and off a phone New chat in the head of Chat's list opens
 * the picker as a modal. The picker's head and its find field, your environments and the managed
 * ones behind the swap row, live and in KubeCoder's order, "Chat with Pilot" first and its pick
 * taken at once; its keys, its two forms and how each closes; on a phone New chat in the head of
 * Chat's list, a page of the home, opens the modal as a view of its own, which closes as the window
 * leaves a phone's width, and a new chat is a view over the list.
 *
 * The worker's fleet holds what its earlier specs left there, so a spec names its environments
 * uniquely and reads their order among the rows, and the managed ones' count by its change.
 */

import type { Locator } from '@playwright/test';
import type { Controller } from '../support/controller';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { EnvPickerPage } from '../support/page-objects/chat-screen-page';
import { PHONE_ZOOM } from '../support/screen';

const PHONE = { width: 390, height: 844 };

/** A unique stem for a spec's environments' ids and names, lower-case. */
const stem = () => makeUnique('env').toLowerCase();

/** The ids among `listed` that are `ours`, in the order listed. */
const among = (listed: string[], ours: string[]) => listed.filter((id) => ours.includes(id));

/** The managed ones' count on the swap row. */
async function managedCount(picker: EnvPickerPage): Promise<number> {
  return Number(await picker.managedCount.textContent());
}

/** Adds an environment of yours, running, named `name`; returns its id. */
async function mine(controller: Controller, id: string, name: string | null, status: 'running' | 'stopped' = 'running') {
  await controller.addEnvironment(id, 'example/Example', { name, status });
  return id;
}

/** The box of `locator`, in the window's pixels. */
const box = async (locator: Locator) => (await locator.boundingBox())!;

test.describe("A new chat's page", () => {
  test('is where Chat’s tab enters in a browser that has opened no chat: "New chat" and the picker on the page', async ({ people, chatScreen, shell, page }) => {
    await people.signIn();
    await chatScreen.open();

    await expect(page).toHaveURL(/#chat\/new$/);
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(chatScreen.line).toBeEmpty();
    await expect(chatScreen.list.newChat).toHaveAttribute('title', 'New chat');
    await expect(chatScreen.head.getByRole('button')).toHaveCount(0);
    await expect(shell.chatTab).toHaveAttribute('aria-current', 'page');
    await expect(shell.screens.locator('a.active')).toHaveCount(1);
    await expect(shell.app).toBeHidden();

    // The page form: the session log's frame with no cross, "Environment", the Pilot row first.
    const picker = chatScreen.picker;
    await expect(picker.root).toBeVisible();
    await expect(picker.root).not.toHaveAttribute('role', 'dialog');
    await expect(picker.close).toHaveCount(0);
    await expect(picker.back).toHaveCount(0);
    await expect(picker.title).toHaveText('Environment');
    await expect(picker.find).toHaveAttribute('placeholder', 'Find an environment');
    await expect(picker.find).not.toBeFocused();
    await expect(picker.list.locator('.ep-row').first()).toHaveText('Chat with Pilot');
    await expect(picker.managed).toContainText('Managed environments');

    // 90 % of the column's text width, 560 px high, centred across the column.
    const column = await box(chatScreen.chat.root.getByTestId('chat'));
    const frame = await box(picker.root);
    expect(frame.height).toBe(560);
    expect(Math.abs(frame.width - (column.width - 48) * 0.9)).toBeLessThan(1);
    expect(Math.abs(frame.x + frame.width / 2 - (column.x + column.width / 2))).toBeLessThan(1);

    // The head keeps the height of the line a pick puts under the title.
    const head = await box(chatScreen.head);
    expect(head.height).toBeGreaterThanOrEqual(60);

    // Projects' tab leaves it, and Back comes to it again.
    await shell.projectsTab.click();
    await expect(chatScreen.root).toBeHidden();
    await expect(shell.app).toBeVisible();
    await page.goBack();
    await expect(chatScreen.root).toBeVisible();
    await expect(picker.root).toBeVisible();
  });

  test("the Pilot row's pick is taken at once and takes the page form away", async ({ people, chatScreen }) => {
    await people.signIn();
    await chatScreen.open();

    await chatScreen.picker.pilot.click();
    await expect(chatScreen.picker.root).toHaveCount(0);
    await expect(chatScreen.title).toHaveText('New chat');
  });

  test('New chat opens the modal over the column, its Pilot row first, and a pick of it closes it', { tag: '@core' }, async ({ people, chatScreen }) => {
    await people.signIn();
    await chatScreen.open();

    await chatScreen.list.newChat.click();
    const modal = chatScreen.modal;
    await expect(modal.root).toHaveAttribute('role', 'dialog');
    await expect(chatScreen.list.newChat).toHaveAttribute('aria-expanded', 'true');
    await expect(modal.title).toHaveText('Environment');
    await expect(modal.close).toHaveAttribute('title', 'Close (Esc)');
    await expect(modal.find).toBeFocused();
    await expect(modal.list.locator('.ep-row').first()).toHaveText('Chat with Pilot');

    // 420 by 440 px, centred in the conversation column.
    const column = await box(chatScreen.conversation);
    const frame = await box(modal.root);
    expect([frame.width, frame.height]).toEqual([420, 440]);
    expect(Math.abs(frame.x + frame.width / 2 - (column.x + column.width / 2))).toBeLessThan(1);
    expect(Math.abs(frame.y + frame.height / 2 - (column.y + column.height / 2))).toBeLessThan(1);

    await modal.pilot.click();
    await expect(modal.root).toHaveCount(0);
    await expect(chatScreen.picker.root).toHaveCount(0);
    await expect(chatScreen.list.newChat).toHaveAttribute('aria-expanded', 'false');
  });

  test('the modal closes on its cross, Esc, a press outside and New chat again, opening each time as new', async ({ people, chatScreen, page }) => {
    await people.signIn();
    await chatScreen.open();
    const modal = chatScreen.modal;

    // The cross, the focus back on New chat.
    await chatScreen.list.newChat.click();
    await modal.find.fill('zzz');
    await modal.close.click();
    await expect(modal.root).toHaveCount(0);
    await expect(chatScreen.list.newChat).toBeFocused();

    // Each opening on your environments with no text; Esc in the field closes it.
    await chatScreen.list.newChat.click();
    await expect(modal.find).toHaveValue('');
    await modal.managed.click();
    await expect(modal.title).toHaveText('Managed environments');
    await page.keyboard.press('Escape');
    await expect(modal.root).toHaveCount(0);
    await expect(chatScreen.list.newChat).toBeFocused();
    await chatScreen.list.newChat.click();
    await expect(modal.title).toHaveText('Environment');
    await expect(modal.managed).toBeVisible();

    // Esc with the focus off the field.
    await modal.pilot.focus();
    await page.keyboard.press('Escape');
    await expect(modal.root).toHaveCount(0);

    // New chat pressed again.
    await chatScreen.list.newChat.click();
    await expect(modal.root).toBeVisible();
    await chatScreen.list.newChat.click();
    await expect(modal.root).toHaveCount(0);

    // A press outside it closes it and does what it does: on the list's find field, which takes the focus.
    await chatScreen.list.newChat.click();
    await chatScreen.list.find.click();
    await expect(modal.root).toHaveCount(0);
    await expect(chatScreen.list.find).toBeFocused();

    // Closed but by a pick, it changed nothing.
    await chatScreen.picker.find.fill('kept');
    await chatScreen.list.newChat.click();
    await modal.close.click();
    await expect(chatScreen.picker.find).toHaveValue('kept');
    await expect(chatScreen.picker.root).toBeVisible();
  });

  test('the modal closes as the screen goes out of sight, no press in the page, and stays closed as it comes back', async ({ people, chatScreen, page }) => {
    await people.signIn();
    await chatScreen.open();
    await page.getByTestId('shell.screens.projects').click();
    await page.goBack();
    await expect(chatScreen.root).toBeVisible();

    await chatScreen.list.newChat.click();
    await expect(chatScreen.modal.root).toBeVisible();
    // Forward leaves the screen with no press outside the modal.
    await page.goForward();
    await expect(chatScreen.root).toBeHidden();
    await expect(chatScreen.modal.root).toHaveCount(0);
    await page.goBack();
    await expect(chatScreen.root).toBeVisible();
    await expect(chatScreen.modal.root).toHaveCount(0);
    await expect(chatScreen.list.newChat).toHaveAttribute('aria-expanded', 'false');
  });

  test("the modal closes as the window crosses a phone's width", async ({ people, chatScreen, page }) => {
    await people.signIn();
    await chatScreen.open();

    await chatScreen.list.newChat.click();
    await expect(chatScreen.modal.root).toBeVisible();
    await page.setViewportSize(PHONE);
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(chatScreen.modal.root).toHaveCount(0);
  });
});

test.describe("The picker's lists", () => {
  test("yours in KubeCoder's order, one line each, the glyph saying whether it runs", async ({ people, controller, chatScreen }) => {
    await people.signIn();
    const at = stem();
    const ids = [
      await mine(controller, `${at}-a`, `${at}-10`),
      await mine(controller, `${at}-b`, `${at}-2`, 'stopped'),
      await mine(controller, `${at}-c`, `${at.toUpperCase()}-3`),
      await mine(controller, `${at}-d`, null),
    ];
    await chatScreen.open();
    const picker = chatScreen.picker;

    // By the label, its numbers as numbers and case-blind, then the id: the unnamed one's label is its id.
    await expect.poll(async () => among(await picker.ids(), ids)).toEqual([`${at}-b`, `${at}-c`, `${at}-a`, `${at}-d`]);
    await expect(picker.env(`${at}-a`)).toHaveText(`${at}-10`);
    await expect(picker.env(`${at}-a`)).toHaveAttribute('title', `${at}-a`);
    await expect(picker.env(`${at}-a`).locator('.ep-name')).not.toHaveClass(/mono/);
    await expect(picker.env(`${at}-d`)).toHaveText(`${at}-d`);
    await expect(picker.env(`${at}-d`)).not.toHaveAttribute('title');
    await expect(picker.env(`${at}-d`).locator('.ep-name')).toHaveClass(/mono/);

    // The glyph, the server with a play where it runs and a square where it does not, with no words.
    await expect(picker.env(`${at}-a`).locator('svg.env-glyph')).toHaveClass(/running/);
    await expect(picker.env(`${at}-b`).locator('svg.env-glyph')).not.toHaveClass(/running/);
    await expect(picker.env(`${at}-b`)).toHaveText(`${at}-2`);
    expect((await box(picker.env(`${at}-a`))).height).toBe(28);
  });

  test('the managed ones behind the swap row, with their count, the arrow back to yours', async ({ people, controller, chatScreen, deploymentSse }) => {
    await people.signIn();
    const at = stem();
    await mine(controller, `${at}-mine`, `${at}-mine`);
    await controller.addEnvironment(`${at}-store`, 'pvginkel/PilotProjects', { name: `pilot-store-${at}`, managedBy: 'pilot' });
    await chatScreen.open();
    // The stream is up before the spec sets off an event (PW-5).
    await deploymentSse.ensureConnected();
    const picker = chatScreen.picker;

    await expect(picker.env(`${at}-mine`)).toBeVisible();
    await expect(picker.env(`${at}-store`)).toHaveCount(0);
    const count = await managedCount(picker);
    await controller.addEnvironment(`${at}-other`, 'example/Example', { name: `${at}-other`, managedBy: 'pilot', status: 'stopped' });
    await expect.poll(() => managedCount(picker)).toBe(count + 1);

    await picker.managed.click();
    await expect(picker.title).toHaveText('Managed environments');
    await expect(picker.back).toHaveAttribute('aria-label', 'Back to your environments');
    await expect(picker.managed).toHaveCount(0);
    await expect(picker.pilot).toHaveCount(0);
    await expect(picker.env(`${at}-store`)).toHaveText(`pilot-store-${at}`);
    await expect(picker.env(`${at}-other`)).toBeVisible();
    await expect(picker.env(`${at}-mine`)).toHaveCount(0);
    await expect(picker.rows).toHaveCount(count + 1);

    await picker.back.click();
    await expect(picker.title).toHaveText('Environment');
    await expect(picker.back).toHaveCount(0);
    await expect(picker.pilot).toBeVisible();
    await expect(picker.env(`${at}-mine`)).toBeVisible();
    // The arrow goes as the managed ones do: the field takes the focus it had.
    await expect(picker.find).toBeFocused();
  });

  test('the find field matches the name and the id over both lists, the managed ones under their heading', async ({ people, controller, chatScreen }) => {
    await people.signIn();
    const at = stem();
    await mine(controller, `${at}-one`, `Alpha-${at}`);
    await mine(controller, `${at}-two`, null);
    await controller.addEnvironment(`${at}-three`, 'example/Example', { name: `alpha-managed-${at}`, managedBy: 'pilot' });
    await chatScreen.open();
    const picker = chatScreen.picker;
    await picker.managed.click();

    // By the name, case-blind, yours first and the managed ones under their heading, from either list.
    await picker.find.fill(`alpha-${at}`.toUpperCase());
    await expect(picker.title).toHaveText('Environment');
    await expect(picker.back).toHaveCount(0);
    await expect(picker.managed).toHaveCount(0);
    await expect(picker.rows).toHaveCount(1);
    await expect(picker.env(`${at}-one`)).toBeVisible();
    await expect(picker.managedHead).toHaveCount(0);
    await picker.find.fill(at);
    await expect.poll(async () => among(await picker.ids(), [`${at}-one`, `${at}-two`, `${at}-three`])).toEqual([`${at}-one`, `${at}-two`, `${at}-three`]);
    await expect(picker.managedHead).toHaveText('Managed environments');
    expect((await box(picker.managedHead)).y).toBeGreaterThan((await box(picker.env(`${at}-two`))).y);
    expect((await box(picker.managedHead)).y).toBeLessThan((await box(picker.env(`${at}-three`))).y);
    // By the id.
    await picker.find.fill(`${at}-TWO`);
    await expect(picker.rows).toHaveCount(1);
    await expect(picker.env(`${at}-two`)).toBeVisible();
    await expect(picker.pilot).toHaveCount(0);

    // "Chat with Pilot" is matched as a name is, and stands first.
    await picker.find.fill('with pil');
    await expect(picker.list.locator('.ep-row').first()).toHaveText('Chat with Pilot');
    await expect(picker.none).toHaveCount(0);

    // No match.
    await picker.find.fill(`${at}-nothing`);
    await expect(picker.rows).toHaveCount(0);
    await expect(picker.none).toHaveText(`No environment matches “${at}-nothing”`);
  });

  test('the rows follow the fleet while the picker shows, the highlight and the scroll kept', async ({ people, controller, chatScreen, page, deploymentSse }) => {
    await people.signIn();
    const at = stem();
    await mine(controller, `${at}-1`, `${at}-1`, 'stopped');
    await chatScreen.open();
    // The stream is up before the spec sets off an event (PW-5).
    await deploymentSse.ensureConnected();
    await chatScreen.list.newChat.click();
    const modal = chatScreen.modal;
    await expect(modal.env(`${at}-1`)).toBeVisible();
    await modal.find.fill(at);
    await page.keyboard.press('ArrowDown');
    await expect(modal.highlighted()).toHaveAttribute('data-env-id', `${at}-1`);

    // Created, then coming to run, renamed and deleted elsewhere.
    await mine(controller, `${at}-0`, `${at}-0`);
    await expect(modal.env(`${at}-0`)).toBeVisible();
    await expect(modal.highlighted()).toHaveAttribute('data-env-id', `${at}-1`);
    await controller.setStatus(`${at}-1`, 'running');
    await expect(modal.env(`${at}-1`).locator('svg.env-glyph')).toHaveClass(/running/);
    await controller.rename(`${at}-0`, `${at}-9`);
    await expect(modal.env(`${at}-0`)).toHaveText(`${at}-9`);
    await expect.poll(async () => among(await modal.ids(), [`${at}-0`, `${at}-1`])).toEqual([`${at}-1`, `${at}-0`]);
    await controller.removeEnvironment(`${at}-0`);
    await expect(modal.env(`${at}-0`)).toHaveCount(0);
    await expect(modal.highlighted()).toHaveAttribute('data-env-id', `${at}-1`);
  });

  test('the scroll is kept as the fleet changes', async ({ people, controller, chatScreen, deploymentSse }) => {
    await people.signIn();
    const at = stem();
    for (let n = 10; n < 40; n += 1) await mine(controller, `${at}-${n}`, `${at}-${n}`);
    await chatScreen.open();
    // The stream is up before the spec sets off an event (PW-5).
    await deploymentSse.ensureConnected();
    const picker = chatScreen.picker;
    await picker.find.fill(at);
    await expect(picker.rows).toHaveCount(30);
    await picker.list.evaluate((list) => void (list.scrollTop = 200));
    await mine(controller, `${at}-50`, `${at}-50`);
    await expect(picker.rows).toHaveCount(31);
    expect(await picker.list.evaluate((list) => list.scrollTop)).toBe(200);
  });

  test('the rows stand as Pilot last read them while the controller does not answer', async ({ people, controller, shell, chatScreen, page, deploymentSse }) => {
    await people.signIn();
    const at = stem();
    await mine(controller, `${at}-kept`, `${at}-kept`);
    await chatScreen.open();
    // The stream is up before the spec sets off an event (PW-5).
    await deploymentSse.ensureConnected();
    await expect(chatScreen.picker.env(`${at}-kept`)).toBeVisible();

    await controller.outage(true);
    await page.reload();
    await expect(chatScreen.picker.env(`${at}-kept`)).toBeVisible();
    await expect(shell.goldBadge('outage')).toBeVisible();
  });
});

test.describe("The picker's keys", () => {
  test('↓ and ↑ move over the Pilot row, the environments and the swap row; Enter picks or swaps', async ({ people, controller, chatScreen, page }) => {
    await people.signIn();
    const at = stem();
    await mine(controller, `${at}-k`, `${at}-k`);
    await chatScreen.open();
    await chatScreen.list.newChat.click();
    const modal = chatScreen.modal;

    await expect(modal.highlighted()).toHaveCount(0);
    await page.keyboard.press('ArrowUp');
    await expect(modal.highlighted()).toHaveText('Chat with Pilot');
    await page.keyboard.press('ArrowDown');
    await expect(modal.highlighted()).toHaveAttribute('data-testid', 'chats.new.picker.env');
    // To the swap row at the list's end, scrolled into view, and Enter swaps.
    const rows = await modal.rows.count();
    for (let n = 0; n < rows + 2; n += 1) await page.keyboard.press('ArrowDown');
    await expect(modal.highlighted()).toHaveAttribute('data-testid', 'chats.new.picker.managed');
    await page.keyboard.press('Enter');
    await expect(modal.title).toHaveText('Managed environments');
    await expect(modal.find).toBeFocused();
    await expect(modal.highlighted()).toHaveCount(0);

    // Typed text highlights the first row; Enter on the Pilot row picks it.
    await modal.back.click();
    await expect(modal.find).toBeFocused();
    await page.keyboard.type(`${at}-k`);
    await expect(modal.highlighted()).toHaveAttribute('data-env-id', `${at}-k`);
    await modal.find.fill('chat with');
    await expect(modal.highlighted()).toHaveText('Chat with Pilot');
    await page.keyboard.press('Enter');
    await expect(modal.root).toHaveCount(0);
    await expect(chatScreen.picker.root).toHaveCount(0);
  });

  test('Esc on the page clears the text, then goes back from the managed ones to yours', async ({ people, chatScreen, page }) => {
    await people.signIn();
    await chatScreen.open();
    const picker = chatScreen.picker;

    await picker.managed.click();
    await picker.find.click();
    await page.keyboard.type('xyz');
    await expect(picker.title).toHaveText('Environment');
    await page.keyboard.press('Escape');
    await expect(picker.find).toHaveValue('');
    await expect(picker.title).toHaveText('Managed environments');
    await page.keyboard.press('Escape');
    await expect(picker.title).toHaveText('Environment');
    await expect(picker.managed).toBeVisible();
    await expect(picker.root).toBeVisible();
    await expect(picker.find).toBeFocused();
  });
});

test.describe("A new chat's page on a phone", () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test("is a view over Chat's list, with nothing picked the page form across it under its head, no tabs, its arrow back to the list", async ({
    people,
    chatScreen,
    shell,
    page,
  }) => {
    await people.signIn();
    await chatScreen.open();
    await chatScreen.list.newChat.click();
    await chatScreen.modal.pilot.click();
    await expect(chatScreen.linePilot).toBeVisible();

    // A reload forgets the pick: the page form across the view under its head.
    await page.reload();
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(chatScreen.line).toBeEmpty();
    await expect(chatScreen.back).toBeVisible();
    const column = await box(chatScreen.chat.root.getByTestId('chat'));
    const frame = await box(chatScreen.picker.root);
    expect(Math.abs(frame.width - (column.width - 24 * PHONE_ZOOM))).toBeLessThan(1);
    expect(frame.y).toBeGreaterThan((await box(chatScreen.head)).y);
    await expect(chatScreen.picker.back).toHaveCount(0);
    // Nowhere to send to: the composer disabled whole.
    await expect(chatScreen.chat.box).toHaveClass(/\boff\b/);
    expect(await box(chatScreen.conversation)).toEqual(await box(chatScreen.root));
    await expect(shell.homeTabs).toHaveCount(0);
    await expect(chatScreen.list.root).toBeHidden();

    await chatScreen.back.click();
    await expect(page).toHaveURL(/#chat\/$/);
    await expect(chatScreen.list.root).toBeVisible();
    await expect(chatScreen.conversation).toHaveCount(0);
    await page.goBack();
    await expect(page.getByTestId('home')).toBeVisible();
    await expect(chatScreen.root).toBeHidden();
  });

  test('Esc is Back from it, as its arrow is', async ({ people, chatScreen, page }) => {
    await people.signIn();
    await chatScreen.open();
    await chatScreen.list.newChat.click();
    await chatScreen.modal.pilot.click();
    await expect(chatScreen.linePilot).toBeVisible();
    // Nothing picked after a reload, the focus in no field.
    await page.reload();
    await expect(chatScreen.picker.root).toBeVisible();

    await page.keyboard.press('Escape');
    await expect(chatScreen.list.root).toBeVisible();
    await expect(chatScreen.conversation).toHaveCount(0);
    await page.keyboard.press('Escape');
    await expect(chatScreen.list.root).toBeVisible();
  });

  test("New chat in the list's head opens the modal as a view of its own, which its arrow, Esc and Back close; a pick opens the new chat's view over the list", async ({
    people,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    await chatScreen.open();
    const modal = chatScreen.modal;

    // The whole view, with no edge, shadow or cross; its arrow back at its left.
    await chatScreen.list.newChat.click();
    await expect(modal.root).toBeVisible();
    await expect(modal.close).toHaveCount(0);
    await expect(modal.back).toHaveAttribute('aria-label', 'Close');
    expect(await box(modal.root)).toEqual(await box(chatScreen.root));
    await expect(modal.root).toHaveCSS('box-shadow', 'none');
    await expect(modal.title).toHaveCSS('font-size', await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--text-lg').trim()));

    // Back takes it off.
    await page.goBack();
    await expect(modal.root).toHaveCount(0);
    await expect(chatScreen.list.root).toBeVisible();

    // The arrow goes back a level, and on your environments closes it.
    await chatScreen.list.newChat.click();
    await modal.managed.click();
    await expect(modal.back).toHaveAttribute('aria-label', 'Back to your environments');
    await modal.back.click();
    await expect(modal.title).toHaveText('Environment');
    await modal.back.click();
    await expect(modal.root).toHaveCount(0);

    // Esc, and a pick: the view closed, the new chat's view in its place.
    await chatScreen.list.newChat.click();
    await page.keyboard.press('Escape');
    await expect(modal.root).toHaveCount(0);
    await chatScreen.list.newChat.click();
    await modal.pilot.click();
    await expect(modal.root).toHaveCount(0);
    await expect(chatScreen.picker.root).toHaveCount(0);
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(page).toHaveURL(/#chat\/new$/);

    // Back from the new chat is the list, and from the list the home.
    await page.goBack();
    await expect(chatScreen.list.root).toBeVisible();
    await page.goBack();
    await expect(page.getByTestId('home')).toBeVisible();
  });

  test("New chat's view closes as the window leaves a phone's width", async ({ people, chatScreen, page }) => {
    await people.signIn();
    await chatScreen.open();

    await chatScreen.list.newChat.click();
    await expect(chatScreen.modal.root).toBeVisible();
    await page.setViewportSize({ width: 1280, height: 720 });
    await expect(chatScreen.modal.root).toHaveCount(0);
    // Its view's entry taken off, `#chat/` off a phone a new chat, beside the list.
    await expect(page).toHaveURL(/#chat\/new$/);
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(chatScreen.title).toBeVisible();
    await expect(chatScreen.list.root).toBeVisible();
  });
});
