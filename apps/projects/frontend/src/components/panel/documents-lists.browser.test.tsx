/**
 * The lists of the side panel's Documents tab (F37), as they come of the timeline and the project
 * document: under the project's own documents the attachments newest first, the files of one call
 * under their folder, then the timeline's documents and reviews newest first, each with its state,
 * Open, *Unsent* or Done, and its stamp; a draft's, what Pilot attached so far alone. While either
 * read is on its way nothing stands under the headings, and "None yet." under a list read empty
 * (F113). That the lists fill from the server, live, and what a read refused leaves of them, is
 * tests/projects/panel.spec.ts's, the project's own documents' rows documents-list.browser.test.tsx's,
 * the find field documents-find.browser.test.tsx's.
 */

import { expect, test } from 'vitest';
import { documentsIn } from '@/hooks/use-panel';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { attached, CAMP, documentsTab } from '@/testing/documents-tab';
import { AT_PROJECT } from '@/testing/on-timeline';
import { timeline } from '@/testing/timeline';

const TITLED = { title: 'The camping trip' };
const NO_ATTACHMENTS = 'None yet. A session attaches reader’s material here: a design, a survey, a log.';

test('lists the attachments newest first, the files of one call under their folder, then the timeline’s documents and reviews newest first, each with its state and stamp', async () => {
  const at = await documentsTab({ timeline: CAMP, projectDocument: TITLED });

  await expect.element(at.projectDocument.title).toHaveTextContent('The camping trip');
  expect(textsOf(at.headings)).toEqual(['Attachments', 'In the timeline']);
  expect(textsOf(at.attachments.title)).toEqual(['Site notes', 'Kit list', 'Weights', 'The map']);
  expect(textsOf(at.attachments.sub)).toEqual(['Campsites · 20 Oct 2026, 10:13', 'kit.md', 'weights.txt', 'We leave on Friday · 20 Oct 2026, 10:11']);
  // The folder its two files came from, on their item, over them.
  await expect.element(at.batches).toHaveLength(1);
  await expect.element(at.batch.title).toHaveTextContent('Invented');
  await expect.element(at.batch.sub).toHaveTextContent('The tent · 20 Oct 2026, 10:12');
  expect(textsOf(at.batches.getByTestId('panel.attachment').getByTestId('panel.row.title'))).toEqual(['Kit list', 'Weights']);
  expect(boxOf(at.batch.root).bottom).toBeLessThanOrEqual(boxOf(at.attachment('attachment-kit-list').root).top);

  expect(textsOf(at.documents.title)).toEqual(['The route', 'Campsites', 'The tent', 'Packing']);
  expect(textsOf(at.documents.sub)).toEqual(['Done · 20 Oct 2026, 09:05', 'Open · 20 Oct 2026, 09:04', 'Unsent · 20 Oct 2026, 09:03', 'Open · 20 Oct 2026, 09:02']);
  expect(at.documents.root.elements().map((row) => row.getAttribute('data-state'))).toEqual(['done', 'open', 'unsent', 'open']);
});

test('stand under the project’s own documents, those right under the find field, each on the one before it, the first heading 14px under the last', async () => {
  const { find, projectDocument, handbook, journal, headings } = await documentsTab({ timeline: CAMP, projectDocument: TITLED });
  await expect.element(headings).toHaveLength(2);

  const field = find.element().parentElement!.getBoundingClientRect();
  const [first, second, third, heading] = [projectDocument.root, handbook.root, journal.root, headings.first()].map(boxOf);
  expect(first!.top - field.bottom).toBeCloseTo(2, 0);
  expect(second!.top).toBeCloseTo(first!.bottom, 0);
  expect(third!.top).toBeCloseTo(second!.bottom, 0);
  expect(heading!.top - third!.bottom).toBeCloseTo(14, 0);
});

test('open each at its own address: an attachment under its item’s, a document at the document’s', async () => {
  const at = await documentsTab({ timeline: CAMP, projectDocument: TITLED });
  await expect.element(at.rows.first()).toBeVisible();
  const hrefs = (rows: Element[]) => rows.map((row) => row.getAttribute('href'));

  expect(hrefs(at.attachments.root.elements())).toEqual(
    [
      ['campsites', 'site-notes'],
      ['tent', 'kit-list'],
      ['tent', 'weights'],
      ['friday', 'the-map'],
    ].map(([item, file]) => `${AT_PROJECT}/items/${item}/attachments/attachment-${file}`),
  );
  expect(hrefs(at.documents.root.elements())).toEqual(['route', 'campsites', 'tent', 'packing'].map((id) => `${AT_PROJECT}/documents/${id}`));
});

test('stand empty under their headings while either read is on its way, the project document’s row named “Project document” until its title is read; then “None yet.” under each list read empty', async () => {
  const at = await documentsTab({});
  const waits = () => {
    expect(textsOf(at.headings)).toEqual(['Attachments', 'In the timeline']);
    for (const none of [at.noAttachments, at.noDocuments, at.attachments.root, at.documents.root, at.failed]) expect(none.query()).toBeNull();
  };
  await expect.element(at.projectDocument.title).toHaveTextContent('Project document');
  await expect.element(at.projectDocument.sub).toHaveTextContent('Project document');
  waits();

  // Either read alone lists nothing.
  await at.redraw({ timeline: CAMP });
  await expect.element(at.projectDocument.title).toHaveTextContent('Project document');
  waits();
  await at.redraw({ projectDocument: TITLED });
  await expect.element(at.projectDocument.title).toHaveTextContent('The camping trip');
  waits();

  await at.redraw({ timeline: timeline([]), projectDocument: TITLED });
  await expect.element(at.projectDocument.title).toHaveTextContent('The camping trip');
  await expect.element(at.noAttachments).toHaveTextContent(NO_ATTACHMENTS);
  await expect.element(at.noDocuments).toHaveTextContent('None yet.');
  expect(at.failed.query()).toBeNull();
});

test('are counted on the tab’s name, each attachment and each document and review of the timeline, once both reads landed; nothing is while one is on its way or failed', () => {
  const read = (data: typeof CAMP | undefined, error: Error | null = null) => ({ data, error });
  const titled = { data: TITLED, error: null };
  expect(documentsIn(read(CAMP), titled).count).toBe(8);
  expect(documentsIn(read(undefined), titled).count).toBe(0);
  expect(documentsIn(read(CAMP), { data: undefined, error: null }).count).toBe(0);
  expect(documentsIn(read(CAMP, new Error('Refused')), titled).count).toBe(0);
});

test('of a draft are what Pilot attached so far, newest first, the files of one call under one row, each with its stamp alone and at its own address; “None yet” before any', async () => {
  const at = await documentsTab({ draft: true, timeline: timeline([]), projectDocument: { title: null } });
  await expect.element(at.noAttachments).toHaveTextContent('None yet. Pilot attaches here what you point it at in the chat: a card, a handover, a design.');
  const count = (unhung_attachments: ReturnType<typeof attached>[]) => documentsIn({ data: timeline([], { unhung_attachments }), error: null }, { data: { title: null }, error: null }).count;
  expect(count([])).toBe(0);

  const files = [attached('The card', 'card.txt', 1, '08:01'), attached('Handover', 'handover.md', 2, '08:02'), attached('Map', 'map.txt', 2, '08:02')];
  expect(count(files)).toBe(3);
  await at.redraw({ draft: true, timeline: timeline([], { unhung_attachments: files }), projectDocument: { title: null } });
  await expect.element(at.attachments.root).toHaveLength(3);
  expect(textsOf(at.headings)).toEqual(['Attachments']);
  for (const none of [at.projectDocument.root, at.noDocuments, at.noAttachments]) expect(none.query()).toBeNull();
  expect(textsOf(at.attachments.title)).toEqual(['Handover', 'Map', 'The card']);
  expect(textsOf(at.attachments.sub)).toEqual(['handover.md', 'map.txt', '20 Oct 2026, 10:01']);
  await expect.element(at.batches).toHaveLength(1);
  await expect.element(at.batch.sub).toHaveTextContent('20 Oct 2026, 10:02');
  expect(at.attachments.root.elements().map((row) => row.getAttribute('href'))).toEqual(['handover', 'map', 'the-card'].map((file) => `${AT_PROJECT}/attachments/attachment-${file}`));
});
