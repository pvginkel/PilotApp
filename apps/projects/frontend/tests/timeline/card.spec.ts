/**
 * A document's card (F24.2) in its project: a document over about 150 words of its own leaves a card
 * on the timeline, its summary (F34) and its count chips on it. Open opens it in its tab at its
 * address, and a segment (F33) opens it at its block's address, at the block, which flashes; a
 * section Pilot settled is its line there (F31.5). What a card draws, a review's among them (F25.1),
 * is src/components/timeline/document-card.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { holdFlashes } from '../support/flash';
import { makeUnique } from '../support/helpers';
import { BLOCK_MARGIN } from '../support/landing';
import { documentAddress } from '../support/page-objects/overlay-page';
import { addressOf } from '../support/page-objects/timeline-page';
import { projectAddress } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

const SUMMARY = 'Where we go, what we take and who drives.';
const PARAGRAPHS = Array.from({ length: 30 }, (_, index) => `Paragraph ${index + 1} of the trip.`).join('\n\n');
const TENT = '```decision id=D1\noptions:\n  - Dome: up in five minutes\n  - Tunnel\nrecommend: Dome\n```\n';
const STOVE = '```decision id=D2\noptions:\n  - Gas\n  - Wood\n```\n';
const PITCH = '```question id=Q1\ndefault: Lake Garda\n```\n';
const VAN = '```action id=A1\n```\n';
const DEFERRED_BIKES = '```decision id=D3\noptions:\n  - Two\n  - Four\nanswer: deferred\nby: agent\nat: 2026-10-20T09:00:00Z\nto: plan\n```\n';

/** A text over the inline line: its summary, its filler and its blocks, each under a heading. */
const TRIP = [
  `---\nsummary: ${SUMMARY}\n---\n`,
  Array.from({ length: 160 }, (_, index) => `word${index}`).join(' '),
  `## Which tent?\n\n${TENT}`,
  `## Which stove?\n\n${STOVE}`,
  `## Where do we pitch?\n\n${PITCH}`,
  `## Book the van\n\n${VAN}`,
  `## How many bikes?\n\n${DEFERRED_BIKES}`,
].join('\n\n');

test.describe('A larger document', () => {
  test('Open opens it in its tab at its address, and closing its tab returns to the project’s', { tag: ['@core', '@flow'] }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    docTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Open'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The long trip', text: TRIP });
    await timeline.open(id);
    const { card } = timeline.item(trip);

    await expect(card.summary).toHaveText(SUMMARY);
    await expect(card.counts).toHaveText(['2 decisions', '1 question', '1 action', '1 deferred']);
    await card.open.click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, trip)));
    await expect(overlay.title).toHaveText('The long trip');
    await expect(overlay.summary).toHaveText(SUMMARY);
    // Pilot's deferral is its section's line (F31.5).
    await expect(overlay.blocks).toHaveCount(4);
    await expect(overlay.settledLine('D3').answer).toHaveText("Deferred to the project's end");

    await docTabs.document(trip).close.click();
    await expect(overlay.root).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(id));
    await expect(card.root).toBeVisible();
  });

  test('a segment opens the overlay at its block’s address, the block flashing at the top of the view, its section’s heading there where it has one', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
  }) => {
    await setDesktopViewport(page, { width: 1280, height: 520 });
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Segment'), members: [me.handle!] });
    // Its last heading's section runs to the text's end and holds the pitch alone: the pitch's own.
    const text = `---\ntitle: The long trip\n---\n\n${TENT}\n${PARAGRAPHS}\n\n${VAN}\n${PARAGRAPHS}\n\n## Where do we pitch?\n\n${PITCH}\n${PARAGRAPHS}`;
    const trip = await projects.place(id, { kind: 'document', title: 'The long trip', text });
    await timeline.open(id);

    await holdFlashes(page);
    await timeline.item(trip).segment('A1').click();
    await expect(page).toHaveURL(await projects.linkAt(addressOf(id, trip, 'A1')));
    const van = overlay.blockAt('A1').root;
    await expect(van).toHaveClass(/\bflash\b/);
    await expect(van).toBeInViewport();
    await expect.poll(() => overlay.topOf(van)).toBe(BLOCK_MARGIN);
    await expect(overlay.blockAt('D1').root).not.toBeInViewport();

    await overlay.segment('Q1').click();
    await expect(overlay.blockAt('Q1').root).toHaveClass(/\bflash\b/);
    await expect.poll(() => overlay.topOf(overlay.document.getByRole('heading', { name: 'Where do we pitch?' }))).toBe(BLOCK_MARGIN);
  });
});
