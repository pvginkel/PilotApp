/**
 * The address (F97) of a block whose section Pilot settled (F31.5), on a card: the document opens in
 * its tab at the block, its section open and none of it a line, and closing the tab returns to the
 * timeline where it was. A settled section's line, what opens it and what folds it back, and an
 * inline document's block address are src/components/timeline/document-settled.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { holdFlashes } from '../support/flash';
import { makeUnique } from '../support/helpers';
import { BLOCK_MARGIN } from '../support/landing';
import { addressOf } from '../support/page-objects/timeline-page';
import { projectAddress } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

const VAN = '```action id=A1\n```\n';
const BIKES = '```decision id=D3\noptions:\n  - Two\n  - Four\nanswer: deferred\nby: agent\nat: 2026-10-20T09:00:00Z\nto: plan\nnote: Once we know who comes.\n```\n';
const WORDS = Array.from({ length: 160 }, (_, index) => `word${index}`).join(' ');
const PARAGRAPHS = Array.from({ length: 30 }, (_, index) => `Paragraph ${index + 1} of the trip.`).join('\n\n');
/** A card's text: past the inline line, its settled section far down. */
const LONG_TRIP = [`${WORDS}\n`, '## Book the van\n', VAN, `${PARAGRAPHS}\n`, '## How many bikes?\n', BIKES, `${PARAGRAPHS}\n`].join('\n');

test.describe('A settled section’s block address', () => {
  test('of a card opens it in its tab at the block, its section open, and closing its tab returns to the project’s address, the timeline where it was', { tag: ['@core', '@flow'] }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    docTabs,
  }) => {
    await setDesktopViewport(page, { width: 1280, height: 520 });
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Card address'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The long trip', text: LONG_TRIP });
    await timeline.open(id);
    await expect(timeline.item(trip).card.root).toBeVisible();

    await holdFlashes(page);
    await timeline.openAt(id, trip, 'D3');
    const bikes = overlay.blockAt('D3');
    await expect(bikes.root).toHaveClass(/\bflash\b/);
    await expect(bikes.root).toBeInViewport();
    await expect.poll(() => overlay.topOf(overlay.settledHead('D3').root)).toBe(BLOCK_MARGIN);
    await expect(overlay.settledLines).toHaveCount(0);
    await expect(page).toHaveURL(await projects.linkAt(addressOf(id, trip, 'D3')));

    await docTabs.document(trip).close.click();
    await expect(overlay.root).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(id));
    await expect(timeline.item(trip).card.root).toBeInViewport();
  });
});
