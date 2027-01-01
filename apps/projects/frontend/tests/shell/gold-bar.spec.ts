/**
 * The gold bar (F125; UC *The gold bar*), the shell's, with what the app's backend has Core tell it: with the
 * controller unreachable, it shows in every open browser, with no reload, off a phone a badge in the top bar, on
 * a phone, with no top bar, a line; and it goes when the controller answers again. What a badge and a line look
 * like, and that a stream that comes back up has them right, are Core's own suites', and what each says is
 * backend/tests/services/test_condition_words.py's. That a controller which answers about one environment turns
 * nothing on (review O2) is backend/tests/services/session_start/test_session_start_loop_placed.py's.
 */

import type { Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { topPage } from '../support/framed-page';
import { waitForUiState } from '../support/helpers';
import { AroundPage } from '../support/page-objects/around-page';

const CLOCK = String.raw`\d\d:\d\d`;
const BADGE = new RegExp(`^Controller unreachable since ${CLOCK}$`);
const PHONE = { width: 390, height: 844 };

/** A browser of the same person's beside the spec's, open at `path`. */
async function openAnother(page: Page, path: string): Promise<AroundPage> {
  const other = await page.context().newPage();
  await other.goto(path);
  const around = new AroundPage(other);
  await expect(around.user).toBeVisible();
  return around;
}

test.describe('The gold bar', () => {
  test('shows the controller unreachable in every open browser, a badge in the top bar off a phone and a line on one, and goes when it answers', { tag: ['@core', '@live'] }, async ({
    page,
    people,
    shell,
    around,
    controller,
  }) => {
    // The backend reads the controller answering at its fleet stream's reconnect, whose backoff
    // grows while the outage holds.
    test.setTimeout(90_000);
    await people.signIn();
    await shell.open();
    await waitForUiState(topPage(page), 'shell.conditions', 'ready');
    const other = await openAnother(page, '/');
    await expect(around.goldBadge('outage')).toHaveCount(0);

    await controller.outage(true);
    for (const each of [around, other]) await expect(each.goldBadge('outage')).toHaveText(BADGE);
    await expect(around.goldLine('outage')).toHaveCount(0);

    // A browser opened while it holds reads it as it opens.
    const late = await openAnother(page, '/');
    await expect(late.goldBadge('outage')).toHaveText(BADGE);

    // On a phone: no top bar and no badge, a line with the badge's words.
    await page.setViewportSize(PHONE);
    await expect(around.goldLine('outage')).toHaveText('Controller unreachable');
    await expect(around.topBar).toHaveCount(0);

    await controller.outage(false);
    await expect(around.goldLine('outage')).toHaveCount(0);
    for (const each of [other, late]) await expect(each.goldBadge('outage')).toHaveCount(0);
  });
});
