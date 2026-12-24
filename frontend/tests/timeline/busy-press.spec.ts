/**
 * A busy button (F148): a press that writes disables its button at once and, once the write has
 * waited a third of a second, turns its icon into the spinner, Lucide's loader turning, until the
 * server answers, so that a quick write never flashes one. That one press writes at a time is
 * src/hooks/use-press.browser.test.tsx's.
 */

import type { Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { slowNetwork } from '../support/network';

const SPINNER = '.lucide-loader-circle';
const NOTICE = 'The site opens in May.\n';

/** How the next press on `testId` stands a tenth of a second after its click, read later by `early()`. */
async function probe(page: Page, testId: string): Promise<void> {
  await page.evaluate((id) => {
    const look = (event: Event) => {
      const button = (event.target as Element).closest(`[data-testid="${id}"]`);
      if (button === null) return;
      document.removeEventListener('click', look, true);
      window.setTimeout(() => {
        const disabled = (button as HTMLButtonElement).disabled;
        const spinner = button.querySelector('.lucide-loader-circle') !== null;
        document.body.dataset.early = JSON.stringify({ disabled, spinner });
      }, 100);
    };
    document.addEventListener('click', look, true);
  }, testId);
}

async function early(page: Page): Promise<{ disabled: boolean; spinner: boolean }> {
  return JSON.parse((await page.locator('body').getAttribute('data-early'))!) as { disabled: boolean; spinner: boolean };
}

test.describe('A busy button', () => {
  test('is disabled at once and, once its write has waited, has the spinner in its icon’s place until the server answers: a notice’s Read', async ({
    page,
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Busy read'), members: [me.handle!] });
    const notice = timeline.item(await projects.place(id, { kind: 'notice', title: 'News', text: NOTICE }));
    await timeline.open(id);
    await expect(notice.read.locator('.lucide-check')).toBeVisible();

    await probe(page, 'timeline.item.read');
    const restore = await slowNetwork(page, 1_500);
    await notice.read.click();
    await expect(notice.read).toBeDisabled();
    await expect(notice.read.locator(SPINNER)).toBeVisible();
    await expect(notice.read.locator('.lucide-check')).toHaveCount(0);
    // A tenth of a second in: disabled, and no spinner yet, so that a quick write never flashes one.
    expect(await early(page)).toEqual({ disabled: true, spinner: false });
    await restore();

    await expect(notice.root).toHaveAttribute('data-state', 'done');
  });
});
