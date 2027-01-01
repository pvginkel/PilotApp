/**
 * The UI's size: a zoom on the page's root, `--zoom` beside it, picked by its slider under the profile
 * menu's Theme and kept in the browser through a reload. At the step kept the app fills its frame, off
 * a phone and on one, with no scroll and no gap. The slider's steps, its drag and its keys are
 * src/components/shell/size-slider.browser.test.tsx's, the type scale and each side of the phone's
 * query src/lib/zoom.browser.test.tsx's, every other step's frame window-frame.browser.test.tsx's, and
 * a measure written back under the size its component's: a drag line's, a row's menu's, a jump's.
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { topPage } from '../support/framed-page';

const PHONE = { width: 390, height: 844 };

const zoomOf = async (page: Page) => {
  const [zoom, property] = await page.evaluate(() => {
    const root = getComputedStyle(document.documentElement);
    return [root.zoom, root.getPropertyValue('--zoom')];
  });
  // The page's zoom, as the browser keeps it, to six digits; `--zoom` holds the step's whole.
  expect(Number(zoom)).toBeCloseTo(Number(property), 5);
  return Number(property);
};

/** `root` fills the shell's frame, with nothing to scroll. */
async function fillsItsFrame(page: Page, root: Locator): Promise<void> {
  const box = (await root.boundingBox())!;
  const room = (await topPage(page).getByTestId('shell.frame.projects').boundingBox())!;
  expect(box.x).toBeCloseTo(room.x, 0);
  expect(box.y).toBeCloseTo(room.y, 0);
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
  test('a step picked in the profile menu zooms the page at once and stands after a reload, the app filling its frame at it, off a phone and on one', { tag: ['@core', '@persist'] }, async ({
    page,
    people,
    shell,
  }) => {
    await people.signIn();
    await shell.open();
    expect(await zoomOf(page)).toBe(1);

    await shell.user.click();
    await shell.size.focus();
    for (let press = 0; press < 3; press += 1) await page.keyboard.press('ArrowRight');
    await expect(shell.size).toHaveAttribute('aria-valuetext', '110%');
    expect(await zoomOf(page)).toBeCloseTo(33 / 30, 6);

    await shell.open();
    expect(await zoomOf(page)).toBeCloseTo(33 / 30, 6);
    const root = page.getByTestId('app-shell.root');
    await expect(shell.side).toBeVisible();
    await fillsItsFrame(page, root);
    const side = (await shell.side.boundingBox())!;
    expect(side.y + side.height).toBeCloseTo(page.viewportSize()!.height, 0);
    await shell.user.click();
    await expect(shell.size).toHaveValue('4');

    await page.setViewportSize(PHONE);
    await shell.open();
    await expect(shell.homeTabs).toBeVisible();
    await fillsItsFrame(page, root);
    const tabs = (await shell.homeTabs.boundingBox())!;
    expect(tabs.y + tabs.height).toBeCloseTo(PHONE.height, 0);
  });
});
