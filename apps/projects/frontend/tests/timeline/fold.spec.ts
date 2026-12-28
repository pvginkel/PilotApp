/**
 * An open item's fold on the timeline (F12.3) is the item's, the record's: it shows live on every
 * other page and over a reload. What the fold draws, what it puts away, its keys and its focus, an
 * archived project's and a phone's are src/components/timeline/item-fold.browser.test.tsx's and
 * item-fold.touch.test.tsx's, a folded item's address timeline-fold.browser.test.tsx's there, and
 * that an item's close clears its fold backend/tests/api/items/test_items_live.py's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { createDeploymentSseHelper } from '../support/helpers/deployment-sse';
import { TimelinePage } from '../support/page-objects/timeline-page';
import { projectAddress } from '../support/projects';

test.describe('An open item’s fold', () => {
  test('is the record’s: the kind in its head folds it and a press on it unfolds it, live on another page and back, and folded it stays over a reload', { tag: ['@core', '@live'] }, async ({
    context,
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Fold'), members: [me.handle!] });
    const notice = await projects.place(id, { kind: 'notice', title: 'Storm tonight', text: 'Tie the tent down.\n' });
    const other = await context.newPage();
    const otherItem = new TimelinePage(other).item(notice);
    await other.goto(projectAddress(id));
    await expect(otherItem.root).toHaveAttribute('data-folded', 'false');
    await createDeploymentSseHelper(other).ensureConnected();
    await timeline.open(id);
    const item = timeline.item(notice);

    await item.kind.click();
    await expect(item.root).toHaveAttribute('data-folded', 'true');
    await expect(item.root).toBeFocused();
    expect((await projects.item(id, notice)).folded).toBe(true);
    // The fold is the item's: the other page shows it, with no press of its own.
    await expect(otherItem.root).toHaveAttribute('data-folded', 'true');

    await timeline.written('fold', notice);
    await item.root.click();
    await expect(item.root).toHaveAttribute('data-folded', 'false');
    await expect(item.root).toHaveAttribute('data-state', 'open');
    expect((await projects.item(id, notice)).folded).toBe(false);
    await expect(otherItem.root).toHaveAttribute('data-folded', 'false');

    // The other page's fold shows here.
    await otherItem.kind.click();
    await expect(otherItem.root).toHaveAttribute('data-folded', 'true');
    await expect(item.root).toHaveAttribute('data-folded', 'true');
    await timeline.open(id);
    await expect(item.root).toHaveAttribute('data-folded', 'true');
  });
});
