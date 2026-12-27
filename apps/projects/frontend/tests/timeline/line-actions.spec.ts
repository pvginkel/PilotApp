/**
 * A done line's title (F13.3) opens the document behind the line in its tab, from the mouse or the
 * keyboard. The line's actions, shown under the mouse (F13.8), are, in src/components/timeline,
 * item-line-acts.browser.test.tsx's, on a screen with no hover item.touch.test.tsx's; a work item's
 * line, its Debrief, which never moves as they show (F26.6, D158), and what its title opens are
 * item.browser.test.tsx's, and the focus back on its Open once the session log closes
 * src/components/shared/pop-sheet.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { documentAddress } from '../support/page-objects/overlay-page';
import { projectAddress } from '../support/projects';

const DECISION = 'Which tent do we take?\n\n```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n';

test.describe('A done line’s title', () => {
  test('opens its document in a tab, from the mouse or the keyboard, a link named by the title', { tag: '@flow' }, async ({ page, people, projects, timeline, docTabs }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Title'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    await projects.answer(decision, 'D1', 'Tunnel');
    await timeline.open(id);
    const item = timeline.item(decision);

    const link = item.line.getByRole('link', { name: 'Which tent?' });
    await expect(link).toHaveAttribute('href', documentAddress(id, decision));
    await expect(link).toHaveAttribute('data-testid', 'timeline.line.title');
    await expect(link).toHaveAttribute('title', 'Which tent?');
    await item.lineTitle.click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, decision)));
    await expect(docTabs.document(decision).root).toBeVisible();
    await expect(page.locator('[data-testid="overlay"][role="tabpanel"]')).toBeVisible();

    await docTabs.document(decision).close.click();
    await expect(page).toHaveURL(projectAddress(id));
    await item.lineTitle.focus();
    await page.keyboard.press('Enter');
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, decision)));
    await expect(docTabs.document(decision).root).toBeVisible();
  });
});
