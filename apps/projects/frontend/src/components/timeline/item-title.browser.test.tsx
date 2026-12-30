/**
 * An item's title on the timeline (F12): one line on every kind that draws one, on a phone too, cut
 * with an ellipsis where it is longer, the whole title its tooltip, a card's *Did not load* staying
 * in its line (F85.1). A folded item's cut is measured against the one-line title, so that a long
 * title's fold cuts its text where a short one's does (F12.3).
 */

import type { ReactNode } from 'react';
import { expect, test } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { ConversationItem } from '@/components/timeline/conversation';
import type { TimelineItem } from '@/hooks/use-timeline';
import { boxOf } from 'pilot-ui/testing/boxes';
import { PITCH, section, TENT, VAN } from '@/testing/document';
import { feedOf } from '@/testing/feed';
import { boxOfItem } from '@/testing/item-box';
import { drawn } from '@/testing/item-line';
import { mount } from '@/testing/mount';
import { OnTimeline } from '@/testing/on-timeline';
import { block, confirmation, conversation, item, option, prose, timeline, wait, work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

/** A title past any row's width, the kind's name before it. */
const long = (what: string) => `${what}: the three campsites along the northern shore of the lake, the ferry times and the shade at each`;
/** A registered document's file, its name the card's title while its text gives none. */
const FILE = 'the-three-campsites-along-the-northern-shore-the-ferry-times-and-the-shade-at-each.md';
const LONG = Array.from({ length: 12 }, (_, index) => `Paragraph ${index + 1}: tie the tent down before the wind turns.`).join('\n\n');

/** The lines the title's box stands on, and whether its text runs past its width. */
function shapeOf(title: Locator): { lines: number; cut: boolean } {
  const { clientHeight, scrollWidth, clientWidth } = title.element();
  return { lines: Math.round(clientHeight / parseFloat(getComputedStyle(title.element()).lineHeight)), cut: scrollWidth > clientWidth };
}

/** The title stands on one line, cut with an ellipsis where it is longer, its whole text its tooltip. */
async function expectOneLine(title: Locator, whole: string, cut = true) {
  await expect.element(title).toHaveTextContent(whole);
  await expect.element(title).toHaveAttribute('title', whole);
  const { whiteSpace, textOverflow } = getComputedStyle(title.element());
  expect({ whiteSpace, textOverflow }).toEqual({ whiteSpace: 'nowrap', textOverflow: 'ellipsis' });
  expect(shapeOf(title)).toEqual({ lines: 1, cut });
}

interface Titled {
  what: string;
  title: string;
  ui: ReactNode;
  /** Where its title stands, in its box unless given. */
  at?: string;
  /** Its title is past its row's width, unless given. */
  cut?: boolean;
}
const kindOf = (what: string, title: string, over: Partial<TimelineItem>, rest: Partial<Titled> = {}): Titled => ({ what, title, ui: drawn(item({ title, ...over })), ...rest });

const DECISION = kindOf('a decision', long('decision'), { body: [{ type: 'block', block: TENT }] });
const REVIEW = kindOf('a review, on its card', long('review'), { kind: 'review', body: [prose('Read the plan through.')], word_count: 4, read_minutes: 1 }, { at: '.doc-card .item-title' });
const DEBRIEF = { id: 'run', title: 'Running the slice', debrief: 'It went well, if slowly.', ended_at: '2026-10-20T08:55:00Z', stage_time: 30, notable: null };
const TITLED: Titled[] = [
  DECISION,
  kindOf('a question', long('question'), { kind: 'question', body: [{ type: 'block', block: PITCH }] }),
  kindOf('an action', long('action'), { kind: 'action', body: [{ type: 'block', block: VAN }] }),
  kindOf('a notice', long('notice'), { kind: 'notice', body: [prose('Tie the tent down.')] }),
  kindOf('a confirmation', long('confirmation'), { kind: 'confirmation', body: [prose('The tag is cut.'), { type: 'block', block: confirmation() }] }),
  kindOf('a document inline', long('document'), { kind: 'document', body: [...section('Which tent?', TENT), ...section('Where do we pitch?', PITCH)], word_count: 7, read_minutes: 1 }),
  REVIEW,
  kindOf('a wait', long('wait'), { kind: 'timed_wait', form: 'wait', wait: wait() }),
  kindOf('a work item', long('work'), { kind: 'work', form: 'work', work: work() }),
  kindOf('the archive question', 'Archive the project?', { kind: 'archive_question', body: [{ type: 'block', block: block({ options: [option('Archive'), option('Keep')] }) }] }, { cut: false }),
  kindOf('a debrief’s notice', `Debrief · ${long('subject')}`, { kind: 'debrief_notice', form: 'debrief_notice', debriefs: [DEBRIEF] }),
  {
    // The title of a conversation's box is the link to its transcript, cut in the title's line.
    what: 'a conversation’s box',
    title: long('conversation'),
    ui: <ConversationItem conversation={conversation({ title: long('conversation') })} fresh={false} onFlashed={() => undefined} onStop={writes().stopConversation} />,
  },
];

test.each(TITLED)('stands on one line, cut with an ellipsis, the whole title its tooltip: $what', async ({ title, ui, at = '.item-title', cut }) => {
  const screen = await mount(<OnTimeline>{ui}</OnTimeline>);
  await expectOneLine(screen.css(at), title, cut);
});

test.each([DECISION, REVIEW])('stands on one line, cut with an ellipsis, the whole title its tooltip, on a phone: $what', async ({ title, ui, at = '.item-title' }) => {
  await page.viewport(390, 844);
  const screen = await mount(<OnTimeline>{ui}</OnTimeline>);
  await expectOneLine(screen.css(at), title);
});

test('a document’s card whose read failed keeps Did not load in its title’s line, the file’s name cut before it', async () => {
  const { root, title } = await boxOfItem(item({ kind: 'review', title: null, file_name: FILE, body: null }));
  const didNotLoad = root.getByTestId('timeline.item.did-not-load');

  await expect.element(didNotLoad).toHaveTextContent('Did not load');
  await expectOneLine(title, FILE);
  const [name, chip, card] = [title, didNotLoad, root.getByTestId('timeline.item.card')].map(boxOf);
  expect(chip.top).toBeGreaterThanOrEqual(name.top);
  expect(chip.bottom).toBeLessThanOrEqual(name.bottom);
  expect(chip.left).toBeGreaterThan(name.right);
  expect(chip.right).toBeLessThanOrEqual(card.right);
});

test('folded, a long title’s item cuts its text where a short title’s does', async () => {
  const storm = (id: string, title: string) => item({ id, kind: 'notice', title, body: [prose(LONG)], folded: true });
  const { item: box } = await feedOf({ data: timeline([storm('short', 'Storm tonight'), storm('long', long('notice'))]) });
  const [short, longer] = [box('short'), box('long')];
  const textAt = (root: Locator) => boxOf(root.getByTestId('timeline.item.text')).top - boxOf(root).top;

  for (const root of [short, longer]) await expect.element(root).toHaveAttribute('data-folded', 'true');
  expect(textAt(longer)).toBeCloseTo(textAt(short), 1);
  expect(boxOf(longer).height).toBeCloseTo(boxOf(short).height, 1);
  expect(shapeOf(longer.getByTestId('timeline.item.title')).lines).toBe(1);
});
