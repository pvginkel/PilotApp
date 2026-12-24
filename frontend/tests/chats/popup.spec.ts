/**
 * The Environments popup's lists (F177.1 to F177.5, F177.12, F177.13), on a new chat's page:
 * KubeCoder's icon beside New chat, pressed while the popup is open; the popup over the screen, how
 * it closes and that it opens on the default list every time; its head; the description's counts; a
 * row, its state's icon and a managed one's "M"; the rows live; the store's row; on a phone a screen of its own
 * over Chat's list, opened from its head.
 *
 * The worker's fleet holds what its earlier specs left there, its store running among yours
 * included, so a spec names its environments uniquely and reads the description's counts by their
 * change; the empty default list's line is out of the suite's reach. What each of KubeCoder's two
 * lists holds, their order and a row's tooltip, its hover, are env-list, fleet and env-row.test.ts's
 * in src/lib/.
 */

import type { Locator } from '@playwright/test';
import type { Controller } from '../support/controller';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { EnvPopupPage } from '../support/page-objects/chat-screen-page';
import { PHONE_ZOOM } from '../support/screen';

const PHONE = { width: 390, height: 844 };

/** A unique stem for a spec's environments' ids and names, lower-case. */
const stem = () => makeUnique('env').toLowerCase();

/** The box of `locator`, in the window's pixels. */
const box = async (locator: Locator) => (await locator.boundingBox())!;

type Status = 'provisioning' | 'starting' | 'running' | 'stopping' | 'stopped' | 'deleting' | 'error';

/** Adds an environment named as its id, of yours or managed by `managedBy`; returns its id. */
async function add(controller: Controller, id: string, status: Status, managedBy: string | null = null) {
  await controller.addEnvironment(id, 'example/Example', { name: id, status, managedBy });
  return id;
}

/** What the default list's description counts as hidden, a kind it leaves out counting none. */
async function hiddenCounts(popup: EnvPopupPage): Promise<{ stopped: number; managed: number }> {
  const text = (await popup.description.count()) === 0 ? '' : await popup.description.innerText();
  const count = (kind: string) => Number(new RegExp(`(\\d+) ${kind}`).exec(text)?.[1] ?? 0);
  return { stopped: count('stopped'), managed: count('managed') };
}

test.describe('The Environments popup', () => {
  test("KubeCoder's icon beside New chat opens it over the screen, pressed while it is open", async ({ people, chatScreen }) => {
    await people.signIn();
    await chatScreen.open();
    const popup = chatScreen.popup;

    await expect(chatScreen.list.envs).toHaveAttribute('title', 'Environments');
    await expect(chatScreen.list.envs).toHaveAttribute('aria-expanded', 'false');
    const newChat = await box(chatScreen.list.newChat);
    const icon = await box(chatScreen.list.envs);
    expect(icon.x - (newChat.x + newChat.width)).toBe(4);

    await chatScreen.list.envs.click();
    await expect(popup.root).toHaveAttribute('role', 'dialog');
    await expect(popup.root).toBeFocused();
    await expect(chatScreen.list.envs).toHaveAttribute('aria-expanded', 'true');
    await expect(chatScreen.list.envs).toHaveClass(/\bon\b/);

    // 90 % of the screen's width up to 640 px, up to 560 px tall, centred both ways over it.
    const screen = await box(chatScreen.root);
    const frame = await box(popup.root);
    expect([frame.width, frame.height]).toEqual([Math.min(screen.width * 0.9, 640), Math.min(560, screen.height - 32)]);
    expect(Math.abs(frame.x + frame.width / 2 - (screen.x + screen.width / 2))).toBeLessThan(1);
    expect(Math.abs(frame.y + frame.height / 2 - (screen.y + screen.height / 2))).toBeLessThan(1);

    // Its head: the title, the eye, Help and the cross.
    await expect(popup.title).toHaveText('Environments');
    await expect(popup.swap).toHaveAttribute('title', 'Show hidden environments');
    await expect(popup.help).toHaveAttribute('title', 'Open Help');
    await expect(popup.help).toHaveAttribute('href', 'https://kubecoder.home/help/');
    await expect(popup.help).toHaveAttribute('target', '_blank');
    await expect(popup.close).toHaveAttribute('title', 'Close (Esc)');
    await expect(popup.exit).toHaveCount(0);
  });

  test('closes on its cross, Esc, a press outside and its icon again, opening on the default list each time', async ({ people, chatScreen, page }) => {
    await people.signIn();
    await chatScreen.open();
    const popup = chatScreen.popup;

    // The cross, the focus back on the icon, the icon no longer pressed.
    await chatScreen.list.envs.click();
    await popup.close.click();
    await expect(popup.root).toHaveCount(0);
    await expect(chatScreen.list.envs).toBeFocused();
    await expect(chatScreen.list.envs).toHaveAttribute('aria-expanded', 'false');
    await expect(chatScreen.list.envs).not.toHaveClass(/\bon\b/);

    // Esc on the hidden list, the eye become Back and keeping the focus; it opens on the default list again.
    await chatScreen.list.envs.click();
    await popup.swap.click();
    await expect(popup.description).toHaveText('hidden');
    await expect(popup.swap).toHaveAttribute('title', 'Back');
    await expect(popup.swap).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(popup.root).toHaveCount(0);
    await chatScreen.list.envs.click();
    await expect(popup.swap).toHaveAttribute('title', 'Show hidden environments');

    // Its icon pressed again.
    await chatScreen.list.envs.click();
    await expect(popup.root).toHaveCount(0);

    // A press outside it, on the page's title.
    await chatScreen.list.envs.click();
    await chatScreen.title.click();
    await expect(popup.root).toHaveCount(0);

    // New chat pressed while it is open: it closes, and the picker opens.
    await chatScreen.list.envs.click();
    await chatScreen.list.newChat.click();
    await expect(popup.root).toHaveCount(0);
    await expect(chatScreen.modal.root).toBeVisible();
  });

  test('closes as the screen goes out of sight, no press in the page, and stays closed as it comes back', async ({ people, chatScreen, page }) => {
    await people.signIn();
    await chatScreen.open();
    await page.getByTestId('shell.screens.projects').click();
    await page.goBack();
    await expect(chatScreen.root).toBeVisible();

    await chatScreen.list.envs.click();
    await expect(chatScreen.popup.root).toBeVisible();
    // Forward leaves the screen with no press outside the popup.
    await page.goForward();
    await expect(chatScreen.root).toBeHidden();
    await expect(chatScreen.popup.root).toHaveCount(0);
    await page.goBack();
    await expect(chatScreen.root).toBeVisible();
    await expect(chatScreen.popup.root).toHaveCount(0);
    await expect(chatScreen.list.envs).toHaveAttribute('aria-expanded', 'false');
  });

  test("closes as the window crosses a phone's width", async ({ people, chatScreen, page }) => {
    await people.signIn();
    await chatScreen.open();

    await chatScreen.list.envs.click();
    await expect(chatScreen.popup.root).toBeVisible();
    await page.setViewportSize(PHONE);
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(chatScreen.popup.root).toHaveCount(0);
  });
});

test.describe("The popup's rows", () => {
  test("a row: one line, the state's icon, the name or the id in mono, a managed one's M at its end", async ({ people, controller, chatScreen }) => {
    await people.signIn();
    const at = stem();
    const states: [Status, string, string][] = [
      ['provisioning', 'tools', 'blue'],
      ['starting', 'play-circle', 'blue'],
      ['running', 'vm-running', 'green'],
      ['stopping', 'stop-circle', 'blue'],
      ['deleting', 'trash', 'blue'],
      ['error', 'error', 'red'],
    ];
    for (const [status] of states) await add(controller, `${at}-${status}`, status);
    // A running one carrying a warning, and a stopped one, which a warning keeps on the default list.
    await add(controller, `${at}-warned`, 'running');
    await controller.addIssue(`${at}-warned`, { severity: 'warning', title: 'Its worker is outdated' });
    await add(controller, `${at}-stopped`, 'stopped');
    await controller.addIssue(`${at}-stopped`, { severity: 'warning', title: 'Its worker is outdated' });
    await controller.addEnvironment(`${at}-unnamed`, 'example/Example', { name: null });
    await add(controller, `${at}-managed`, 'error', 'pilot');
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;

    const icons: [string, string, string][] = [
      ...states.map(([status, icon, tone]): [string, string, string] => [`${at}-${status}`, icon, tone]),
      [`${at}-warned`, 'warning', 'yellow'],
      [`${at}-stopped`, 'vm-outline', 'grey'],
    ];
    for (const [id, icon, tone] of icons) {
      const state = popup.env(id).locator('svg.ek-state');
      await expect(state).toHaveAttribute('data-icon', icon);
      await expect(state).toHaveClass(new RegExp(`\\b${tone}\\b`));
    }

    const row = popup.env(`${at}-running`);
    expect((await box(row)).height).toBe(28);
    await expect(row.getByTestId('chats.envs.popup.env.name')).toHaveText(`${at}-running`);
    await expect(row.getByTestId('chats.envs.popup.env.name')).not.toHaveClass(/mono/);
    await expect(row.getByTestId('chats.envs.popup.env.badge')).toHaveCount(0);
    await expect(popup.env(`${at}-unnamed`).getByTestId('chats.envs.popup.env.name')).toHaveText(`${at}-unnamed`);
    await expect(popup.env(`${at}-unnamed`).getByTestId('chats.envs.popup.env.name')).toHaveClass(/mono/);

    // The managed one's "M", untinted, at the row's end, its tooltip the client.
    const managed = popup.env(`${at}-managed`);
    const badge = managed.getByTestId('chats.envs.popup.env.badge');
    await expect(badge).toHaveText('M');
    await expect(badge).toHaveAttribute('title', 'Managed by pilot');
    const end = await box(managed);
    const mark = await box(badge);
    expect(Math.round(end.x + end.width - (mark.x + mark.width))).toBe(4);

    // No row is selected: none takes the focus, a press on one does nothing, and the popup stays.
    await expect(row).not.toHaveAttribute('tabindex');
    await row.click();
    await expect(row).not.toBeFocused();
    await expect(popup.root).toBeVisible();
  });

  test('the rows follow the fleet while the popup shows: a state, a name, an issue, one created and one deleted', async ({ people, controller, chatScreen }) => {
    await people.signIn();
    const at = stem();
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const before = await hiddenCounts(popup);

    const id = await add(controller, `${at}-1`, 'running');
    await expect(popup.env(id).locator('svg.ek-state')).toHaveAttribute('data-icon', 'vm-running');
    await controller.setStatus(id, 'stopping');
    await expect(popup.env(id).locator('svg.ek-state')).toHaveAttribute('data-icon', 'stop-circle');

    // Stopped cleanly, it leaves the default list for the hidden one; an issue brings it back.
    await controller.setStatus(id, 'stopped');
    await expect(popup.env(id)).toHaveCount(0);
    await expect.poll(() => hiddenCounts(popup)).toEqual({ stopped: before.stopped + 1, managed: before.managed });
    await controller.addIssue(id, { severity: 'warning', title: 'Its worker is outdated' });
    await expect(popup.env(id).locator('svg.ek-state')).toHaveAttribute('data-icon', 'vm-outline');
    await expect(popup.env(id)).toHaveAttribute('title', /Warning: Its worker is outdated/);

    await controller.rename(id, `${at}-renamed`);
    await expect(popup.env(id).getByTestId('chats.envs.popup.env.name')).toHaveText(`${at}-renamed`);

    await controller.removeEnvironment(id);
    await expect(popup.env(id)).toHaveCount(0);
  });

  test('the rows stand as Pilot last read them while the controller does not answer', async ({ people, controller, shell, chatScreen, page }) => {
    await people.signIn();
    const at = stem();
    const id = await add(controller, `${at}-kept`, 'running');
    await chatScreen.open();
    await chatScreen.list.envs.click();
    await expect(chatScreen.popup.env(id)).toBeVisible();

    await controller.outage(true);
    await page.reload();
    await chatScreen.list.envs.click();
    await expect(chatScreen.popup.env(id)).toBeVisible();
    await expect(shell.goldBadge('outage')).toBeVisible();
  });

  test("the store's row: pilot-store, managed by Pilot, with its M, on the hidden list while it is clean", async ({ people, controller, chatScreen }) => {
    await people.signIn();
    const at = stem();
    const store = `${at}-store`;
    await controller.addEnvironment(store, 'pvginkel/PilotProjects', { name: `pilot-store-${at}`, managedBy: 'pilot' });
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;

    await expect(popup.rows.first()).toBeVisible();
    await expect(popup.env(store)).toHaveCount(0);
    await popup.swap.click();
    await expect(popup.env(store).getByTestId('chats.envs.popup.env.name')).toHaveText(`pilot-store-${at}`);
    await expect(popup.env(store).getByTestId('chats.envs.popup.env.badge')).toHaveAttribute('title', 'Managed by pilot');

    // Troubled, it is on the default list.
    await controller.addIssue(store, { severity: 'warning', title: 'Its worker is outdated' });
    await expect(popup.env(store)).toHaveCount(0);
    await popup.swap.click();
    await expect(popup.env(store).locator('svg.ek-state')).toHaveAttribute('data-icon', 'warning');
  });
});

test.describe('The Environments popup on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test("is a screen of its own over Chat's list, opened from its head, its arrow back at its left and no cross; its arrow, Esc and Back close it", async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const at = stem();
    const id = await add(controller, `${at}-1`, 'running', 'pilot');
    await controller.addIssue(id, { severity: 'warning', title: 'Its worker is outdated' });
    await chatScreen.open();
    const popup = chatScreen.popup;

    await chatScreen.list.envs.click();
    await expect(popup.root).toBeVisible();
    expect(await box(popup.root)).toEqual(await box(chatScreen.root));
    await expect(popup.root).toHaveCSS('box-shadow', 'none');
    await expect(popup.close).toHaveCount(0);
    await expect(popup.exit).toHaveAttribute('aria-label', 'Close');
    expect((await box(popup.exit)).x).toBeLessThan((await box(popup.title)).x);
    await expect(popup.title).toHaveCSS('font-size', await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--text-lg').trim()));

    // A row 40 px with no tooltip; the hidden list's Back beside the title.
    expect((await box(popup.env(id))).height).toBeCloseTo(40 * PHONE_ZOOM, 1);
    await expect(popup.env(id)).not.toHaveAttribute('title');
    await popup.swap.click();
    await expect(popup.description).toHaveText('hidden');

    // Back takes it off; it opens on the default list again.
    await page.goBack();
    await expect(popup.root).toHaveCount(0);
    await expect(chatScreen.list.root).toBeVisible();
    await chatScreen.list.envs.click();
    await expect(popup.swap).toHaveAttribute('title', 'Show hidden environments');

    // Its arrow, then Esc.
    await popup.exit.click();
    await expect(popup.root).toHaveCount(0);
    await chatScreen.list.envs.click();
    await page.keyboard.press('Escape');
    await expect(popup.root).toHaveCount(0);

    // Back from the list is the home.
    await expect(chatScreen.list.root).toBeVisible();
    await page.goBack();
    await expect(page.getByTestId('home')).toBeVisible();
  });

  test("closes as the window leaves a phone's width", async ({ people, chatScreen, page }) => {
    await people.signIn();
    await chatScreen.open();

    await chatScreen.list.envs.click();
    await expect(chatScreen.popup.root).toBeVisible();
    await page.setViewportSize({ width: 1280, height: 720 });
    await expect(chatScreen.popup.root).toHaveCount(0);
    // Its view's entry taken off, `#chat/` off a phone a new chat, beside the list.
    await expect(page).toHaveURL(/#chat\/new$/);
    await expect(chatScreen.title).toHaveText('New chat');
    await expect(chatScreen.title).toBeVisible();
    await expect(chatScreen.list.root).toBeVisible();
  });
});
