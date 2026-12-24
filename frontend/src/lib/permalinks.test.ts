/**
 * When a link's words stand for its thing's name (F186.6); a link as it is drawn is
 * tests/timeline/references.spec.ts's, and what each link names, its short form and its slugs read by
 * the ids, the server's.
 */

import { describe, expect, test } from 'vitest';
import type { Thing } from '@/hooks/use-permalink';
import { cutName, NAME, wordsAreLink } from '@/lib/permalinks';

const at = (path: string) => `https://pilot.example.com/projects/camping/${path}`;

const thing = (kind: Thing['kind'], path: string, name: string, over: Partial<Thing> = {}): Thing => ({
  kind,
  name,
  title: name,
  link: at(path),
  excerpt: null,
  gone: false,
  item: null,
  block: null,
  task: null,
  note: null,
  attachment: null,
  role: null,
  ...over,
});
const item = (seq: number, kind: NonNullable<Thing['item']>['kind']): Thing['item'] => ({ id: `item-${seq}`, seq, kind, icon_kind: kind });
const FONT_ASK: Partial<Thing> = { block: { id: 'D2', kind: 'decision', confirmation: false } };

const TASK = thing('task', 'plan/t1-pitch-the-tent', 'Pitch the tent', { task: { id: 't1', status: 'in_progress' } });
const TASKS_NOTE = thing('note', 'plan/notes/n1-mind-the-slope', 'Mind the slope', { note: { id: 'n1', step: 't1' } });
const PLANS_NOTE = thing('note', 'plan/notes/n2-bring-the-map', 'Bring the map', { note: { id: 'n2', step: null } });
const TENT = thing('item', 'items/3-which-tent', 'Which tent we take to the lake this summer, the light dome or the roomy tunnel with its porch and vents', { item: item(3, 'notice') });
const TENT_CUT = 'Which tent we take to the lake this summer, the light dome or the roomy tunnel w…';
const FONT = thing('block', 'items/4-the-font/blocks/D2-which-font', 'Which font?', { item: item(4, 'decision'), ...FONT_ASK });
const HANDBOOK = thing('document', 'handbook', 'Camp rules', { role: 'handbook' });
const JOURNAL = thing('document', 'journal', 'Trip log', { role: 'journal' });
const DRAFT = thing('document', 'project', 'The plan', { role: 'draft' });
const DRAFTS_FONT = thing('block', 'project/blocks/D2-which-font', 'Which font?', FONT_ASK);
const MAP = thing('attachment', 'attachments/1/route.pdf', 'Route map', { item: item(3, 'notice'), attachment: { id: 'a1', content_type: 'application/pdf', size: 2048 } });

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
