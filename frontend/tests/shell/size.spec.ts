/**
 * The UI's size: a zoom on the page's root, `--zoom` beside it, its slider under the profile
 * menu's Theme between a small A and a large one, and one type scale, the desktop's. Five steps a
 * thirtieth apart, 97, 100, 103, 107 and 110 %, until one is picked the second off a phone and the
 * fourth on one, a window that crosses the phone's query taking the other; a tap on the track and
 * the arrows zoom the page at once, a drag once let go, and the pick is kept in the browser through
 * a reload, on either side of the query. At every step the page fills the window, with no scroll
 * and no gap, the sign-in gate's screens too, and a width in `vw` takes the share of the window it
 * takes at 100 %.
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

const STEPS = [29 / 30, 1, 31 / 30, 32 / 30, 33 / 30];
const PHONE = { width: 390, height: 844 };
const DESKTOP = { width: 1280, height: 800 };
/** The type scale, xs to 2xl. */
const SCALE = ['12px', '13.5px', '15px', '16px', '17.5px', '20px'];

const zoomOf = async (page: Page) => {
  const [zoom, property] = await page.evaluate(() => [
    document.documentElement.style.zoom,
    document.documentElement.style.getPropertyValue('--zoom'),
  ]);
  // The page's zoom, as the browser keeps it, to six digits; `--zoom` holds the step's whole.
  expect(Number(zoom)).toBeCloseTo(Number(property), 5);
  return Number(property);
};

const scaleOf = (page: Page) =>
  page.evaluate(() => ['xs', 'sm', 'base', 'lg', 'xl', '2xl'].map((size) => getComputedStyle(document.documentElement).getPropertyValue(`--text-${size}`).trim()));

/** The body's size, `--text-base`, in the window's pixels. */
const bodyInTheWindow = (page: Page) =>
  page.evaluate(() => {
    const probe = document.createElement('div');
    probe.style.cssText = 'position: absolute; height: var(--text-base)';
    document.body.append(probe);
    const { height } = probe.getBoundingClientRect();
    probe.remove();
    return height;
  });

const keptSize = (page: Page) =>
  page.evaluate(() => (JSON.parse(localStorage.getItem('pilot') ?? '{}') as { size?: number }).size ?? null);

/** Keeps a step in the browser, as a pick would, for the next load. */
const keepSize = (page: Page, step: number) =>
  page.evaluate((size) => localStorage.setItem('pilot', JSON.stringify({ ...JSON.parse(localStorage.getItem('pilot') ?? '{}'), size })), step);

/** Where the slider's thumb stands at a step, in the window's pixels: 8 px in at each end of its 112. */
async function stepPoint(slider: Locator, step: number): Promise<{ x: number; y: number }> {
  const box = (await slider.boundingBox())!;
  return { x: box.x + (box.width * (8 + 24 * step)) / 112, y: box.y + box.height / 2 };
}

/** The app's frame fills the window, with nothing to scroll. */
async function fillsTheWindow(page: Page, frame: Locator): Promise<void> {
  const box = (await frame.boundingBox())!;
  const room = await page.evaluate(() => ({ width: innerWidth, height: innerHeight }));
  expect(box.x).toBeCloseTo(0, 0);
  expect(box.y).toBeCloseTo(0, 0);
  expect(box.width).toBeCloseTo(room.width, 0);
  expect(box.height).toBeCloseTo(room.height, 0);
  expect(
    await page.evaluate(() => {
      window.scrollTo(10_000, 10_000);
      return [scrollX, scrollY];
    }),
  ).toEqual([0, 0]);
}

test.describe('The UI’s size', () => {
  test('stands at 100 % until one of its five steps is picked; the arrows and a tap zoom the page at once, kept through a reload', { tag: '@core' }, async ({
    page,
    people,
    shell,
  }) => {
    await people.signIn();
    await shell.open();
    expect(await zoomOf(page)).toBe(1);

    await shell.user.click();
    await expect(shell.size).toHaveAttribute('min', '0');
    await expect(shell.size).toHaveAttribute('max', '4');
    await expect(shell.size).toHaveValue('1');
    await expect(shell.size).toHaveAttribute('aria-valuetext', '100%');
    expect(await keptSize(page)).toBeNull();

    await shell.size.focus();
    await page.keyboard.press('ArrowRight');
    await expect(shell.size).toHaveAttribute('aria-valuetext', '103%');
    expect(await zoomOf(page)).toBeCloseTo(STEPS[2], 6);
    expect(await keptSize(page)).toBe(2);
    await page.keyboard.press('ArrowLeft');
    await page.keyboard.press('ArrowLeft');
    await expect(shell.size).toHaveAttribute('aria-valuetext', '97%');
    expect(await zoomOf(page)).toBeCloseTo(STEPS[0], 6);
    expect(await keptSize(page)).toBe(0);

    const fourth = await stepPoint(shell.size, 3);
    await page.mouse.click(fourth.x, fourth.y);
    await expect(shell.size).toHaveValue('3');
    await expect(shell.size).toHaveAttribute('aria-valuetext', '107%');
    expect(await zoomOf(page)).toBeCloseTo(STEPS[3], 6);
    expect(await keptSize(page)).toBe(3);
    await expect(shell.profileMenu).toBeVisible();

    await shell.open();
    expect(await zoomOf(page)).toBeCloseTo(STEPS[3], 6);
    await shell.user.click();
    await expect(shell.size).toHaveValue('3');
  });

  test('has one type scale, the desktop’s, which a phone takes at 107 % until a step is picked, its body reading 16 px; a window that crosses the phone’s query takes the other default, and a pick stands on either side', async ({
    page,
    people,
    shell,
  }) => {
    await page.setViewportSize(PHONE);
    await people.signIn();
    await shell.open();
    await expect(shell.homeTabs).toBeVisible();
    expect(await zoomOf(page)).toBeCloseTo(STEPS[3], 6);
    expect(await scaleOf(page)).toEqual(SCALE);
    expect(await bodyInTheWindow(page)).toBeCloseTo(16, 1);

    await page.setViewportSize(DESKTOP);
    await expect(shell.topBar).toBeVisible();
    expect(await zoomOf(page)).toBe(1);
    expect(await scaleOf(page)).toEqual(SCALE);
    expect(await bodyInTheWindow(page)).toBeCloseTo(15, 1);
    await page.setViewportSize(PHONE);
    await expect(shell.topBar).toHaveCount(0);
    expect(await zoomOf(page)).toBeCloseTo(STEPS[3], 6);
    expect(await keptSize(page)).toBeNull();

    // Picked on a phone, a step stands off one, and back on one.
    await shell.open();
    await expect(shell.homeTabs).toBeVisible();
    await shell.user.click();
    await expect(shell.size).toHaveValue('3');
    await expect(shell.size).toHaveAttribute('aria-valuetext', '107%');
    await shell.size.focus();
    await page.keyboard.press('ArrowLeft');
    await expect(shell.size).toHaveAttribute('aria-valuetext', '103%');
    expect(await keptSize(page)).toBe(2);
    await page.setViewportSize(DESKTOP);
    await expect(shell.topBar).toBeVisible();
    expect(await zoomOf(page)).toBeCloseTo(STEPS[2], 6);
    await page.setViewportSize(PHONE);
    await expect(shell.topBar).toHaveCount(0);
    expect(await zoomOf(page)).toBeCloseTo(STEPS[2], 6);
  });

  test('leaves Esc the shell’s while it has the focus: Esc after the arrows closes the profile menu', async ({ page, people, shell }) => {
    await people.signIn();
    await shell.open();
    await shell.user.click();

    await shell.size.focus();
    await page.keyboard.press('ArrowRight');
    await expect(shell.size).toHaveAttribute('aria-valuetext', '103%');
    await expect(shell.size).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(shell.profileMenu).toBeHidden();
    expect(await zoomOf(page)).toBeCloseTo(STEPS[2], 6);
  });

  test('moves its thumb alone under a drag, and zooms the page once it is let go', async ({ page, people, shell }) => {
    await people.signIn();
    await shell.open();
    await shell.user.click();

    const from = await stepPoint(shell.size, 1);
    const to = await stepPoint(shell.size, 4);
    await page.mouse.move(from.x, from.y);
    await page.mouse.down();
    await page.mouse.move(to.x, to.y, { steps: 8 });
    await expect(shell.size).toHaveValue('4');
    await expect(shell.size).toHaveAttribute('aria-valuetext', '110%');
    expect(await zoomOf(page)).toBe(1);
    expect(await keptSize(page)).toBeNull();

    await page.mouse.up();
    await expect.poll(() => zoomOf(page)).toBeCloseTo(STEPS[4], 6);
    expect(await keptSize(page)).toBe(4);
    await expect(shell.size).toHaveValue('4');
  });

  test('fills the window at every step, off a phone and on one, with no scroll and no gap', async ({ page, people, shell }) => {
    await people.signIn();
    const root = page.getByTestId('app-shell.root');

    await shell.open();
    for (const step of STEPS.keys()) {
      await keepSize(page, step);
      await shell.open();
      expect(await zoomOf(page)).toBeCloseTo(STEPS[step], 6);
      await expect(shell.side).toBeVisible();
      await fillsTheWindow(page, root);
      const side = (await shell.side.boundingBox())!;
      expect(side.y + side.height).toBeCloseTo(await page.evaluate(() => innerHeight), 0);
    }

    await page.setViewportSize(PHONE);
    for (const step of STEPS.keys()) {
      await keepSize(page, step);
      await shell.open();
      expect(await zoomOf(page)).toBeCloseTo(STEPS[step], 6);
      await expect(shell.homeTabs).toBeVisible();
      await fillsTheWindow(page, root);
      const tabs = (await shell.homeTabs.boundingBox())!;
      expect(tabs.y + tabs.height).toBeCloseTo(PHONE.height, 0);
    }
  });

  test('the sign-in gate’s screen fills the window at a step', async ({ page, auth }) => {
    await page.addInitScript(() => localStorage.setItem('pilot', JSON.stringify({ size: 4 })));
    await auth.createSession({ name: 'No Roles', roles: [] });
    await page.goto('/');

    const screen = page.getByTestId('auth.gate.forbidden');
    await expect(screen).toBeVisible();
    expect(await zoomOf(page)).toBeCloseTo(STEPS[4], 6);
    await fillsTheWindow(page, screen);
  });

  test('a width in vw takes the share of the window it takes at 100 %: a dialog on a phone, 32 px of its own short of the window', async ({
    page,
    people,
    projects,
    projectHead,
  }) => {
    await page.setViewportSize(PHONE);
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Size'), members: [me.handle!] });
    const dialog = projectHead.dialog('archive');

    await projectHead.open(id);
    for (const step of [1, 4]) {
      await keepSize(page, step);
      await projectHead.open(id);
      await projectHead.menuButton.click();
      await projectHead.menuItem('archive').click();
      const box = (await dialog.root.boundingBox())!;
      expect(box.width).toBeCloseTo(PHONE.width - 32 * STEPS[step], 0);
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(PHONE.width);
      await dialog.cancel.click();
    }
  });
});
