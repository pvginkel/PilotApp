/**
 * When a link's words stand for its thing's name (F186.6), a block of the same document's among them;
 * which links the server is asked of; and the link a streamed text ends on (F40.4). A link as it is
 * drawn is src/components/shared/reference.browser.test.tsx's, and what each link names, its short
 * form and its slugs read by the ids, the server's.
 */

import { describe, expect, test } from 'vitest';
import type { Thing } from '@/hooks/use-permalink';
import { cutName, NAME, openLinkAtEnd, ownOf, readable, wordsAreLink } from '@/lib/permalinks';
import { itemOf, linkTo as at, TENT, TENT_CUT, thing } from '@/testing/things';

const FONT_ASK: Partial<Thing> = { block: { id: 'D2', kind: 'decision', confirmation: false } };

const TASK = thing('task', 'plan/t1-pitch-the-tent', 'Pitch the tent', { task: { id: 't1', status: 'in_progress' } });
const TASKS_NOTE = thing('note', 'plan/notes/n1-mind-the-slope', 'Mind the slope', { note: { id: 'n1', step: 't1' } });
const PLANS_NOTE = thing('note', 'plan/notes/n2-bring-the-map', 'Bring the map', { note: { id: 'n2', step: null } });
const FONT = thing('block', 'items/4-the-font/blocks/D2-which-font', 'Which font?', { item: itemOf(4, 'decision'), ...FONT_ASK });
const HANDBOOK = thing('document', 'handbook', 'Camp rules', { role: 'handbook' });
const JOURNAL = thing('document', 'journal', 'Trip log', { role: 'journal' });
const DRAFT = thing('document', 'project', 'The plan', { role: 'draft' });
const DRAFTS_FONT = thing('block', 'project/blocks/D2-which-font', 'Which font?', FONT_ASK);
const MAP = thing('attachment', 'attachments/1/route.pdf', 'Route map', { item: itemOf(3, 'notice'), attachment: { id: 'a1', content_type: 'application/pdf', size: 2048 } });

/** The words a link shows: its thing's name where its own words are the link. */
const shown = (words: string, link: string, of: Thing) => (wordsAreLink(words, link, of) ? cutName(of.name, NAME) : words);

describe('A link whose words are', () => {
  test.each<[words: string, link: string, of: Thing, name: string]>([
    ['plan/t1', at('plan/t1-pitch-the-tent'), TASK, 'Pitch the tent'],
    ['plan/t1-pitch-the-tent', at('plan/t1'), TASK, 'Pitch the tent'],
    ['plan/t1-an-old-title', at('plan/t1-pitch-the-tent'), TASK, 'Pitch the tent'],
    ['plan/notes/n1', at('plan/notes/n1-mind-the-slope'), TASKS_NOTE, 'Mind the slope'],
    ['plan/notes/n2-bring-the-map', at('plan/notes/n2'), PLANS_NOTE, 'Bring the map'],
    ['items/3-which-tent', at('items/3'), TENT, TENT_CUT],
    ['inbox/3-which-tent', at('items/3-which-tent'), TENT, TENT_CUT],
    ['items/4/blocks/D2', at('items/4-the-font/blocks/D2-which-font'), FONT, 'Which font?'],
    ['handbook', at('handbook'), HANDBOOK, 'Camp rules'],
    ['journal', at('journal'), JOURNAL, 'Trip log'],
    ['project', at('project'), DRAFT, 'The plan'],
    ['project/blocks/D2-which-font', at('project/blocks/D2'), DRAFTS_FONT, 'Which font?'],
    ['attachments/1/route.pdf', at('attachments/1/route.pdf'), MAP, 'Route map'],
  ])('its thing’s own path after the project’s folder, %s, short or with slugs, its ids deciding, is the thing’s name', (words, link, of, name) => {
    expect(shown(words, link, of)).toBe(name);
  });

  test.each<[words: string, link: string, of: Thing]>([
    ['plan/notes/n2', at('plan/notes/n1'), TASKS_NOTE],
    // A path of the right shape on another id.
    ['items/3/blocks/D2', at('items/4/blocks/D2'), FONT],
  ])('another thing’s path, %s, keeps them', (words, link, of) => {
    expect(shown(words, link, of)).toBe(words);
  });
});

describe('A link in a document’s prose', () => {
  const DOCUMENT = at('items/4-the-font');

  test('to a block of the same document, `[D2](#D2)`, is the block’s link, its words the block’s name where they are its id, other words kept', () => {
    const link = ownOf('#D2', DOCUMENT)!;
    expect(link).toBe(`${DOCUMENT}/blocks/D2`);
    expect(shown('D2', link, FONT)).toBe('Which font?');
    expect(shown('the font question', link, FONT)).toBe('the font question');
  });

  test('to the dashboard, `#dash`, is no block’s', () => {
    expect(ownOf('#dash', DOCUMENT)).toBeNull();
  });
});

test('A link is asked of the server up to the 2048 characters its read takes, and no longer one', () => {
  const link = `${at('items/3')}#dash/`;
  expect(readable(link.padEnd(2048, 'x'))).toBe(true);
  expect(readable(link.padEnd(2049, 'x'))).toBe(false);
});

test('A streamed text ends on a link while the next delta may go on with it, and no longer once more has come', () => {
  expect(openLinkAtEnd(`Take ${TENT.link}`)).toBe(TENT.link);
  expect(openLinkAtEnd(`Take ${TENT.link} first.`)).toBeNull();
});
