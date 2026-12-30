/**
 * The Documents tab's find field (F37.5), "Find a document", the project list's, at the tab's top,
 * its edge where a row's icon starts: it filters every row as one types, on its title and the line
 * under it but for the stamp, the project's own documents, the attachments, a batch's files on
 * their folder's row too, and the timeline's documents by their state; a list with no match goes,
 * its heading with it; where nothing matches one muted line says so; Esc clears it. A list drawn
 * again keeps the field's focus and its caret. A draft's tab and a new project's have the field too.
 */

import { expect, test } from 'vitest';
import { userEvent } from 'vitest/browser';
import { NewPanel } from '@/components/panel/panel';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { attached, CAMP, documentsTab } from '@/testing/documents-tab';
import { mount } from '@/testing/mount';
import { InProject } from '@/testing/on-timeline';
import { item, timeline } from '@/testing/timeline';

const TITLED = { title: 'The camping trip' };

test('stands at the tab’s top, 14px under it, its edge where a row’s icon starts, the project document right under it', async () => {
  const { body, find, projectDocument } = await documentsTab({ timeline: CAMP, projectDocument: TITLED });

  await expect.element(find).toHaveAttribute('placeholder', 'Find a document');
  await expect.element(find).toHaveAccessibleName('Find a document');
  const field = find.element().parentElement!.getBoundingClientRect();
  expect(field.top - boxOf(body).top).toBeCloseTo(14, 0);
  expect(field.left).toBeCloseTo(boxOf(projectDocument.root.css('svg.icon')).left, 0);
  expect(boxOf(projectDocument.root).top - field.bottom).toBeCloseTo(2, 0);
});

test('filters every row on its title and the line under it as one types, a list with no match gone with its heading, one muted line where nothing matches, Esc clearing it', async () => {
  const at = await documentsTab({ timeline: CAMP, projectDocument: TITLED });
  const gone = (...parts: { query: () => Element | null }[]) => parts.forEach((part) => expect(part.query()).toBeNull());

  // As it is typed, in any case: the batch on The tent by the item under its folder's row, both
  // its files with it, and the document by its title; the project's own documents gone.
  await at.find.click();
  await userEvent.keyboard('TENT');
  await expect.element(at.attachments.root).toHaveLength(2);
  expect(textsOf(at.headings)).toEqual(['Attachments', 'In the timeline']);
  expect(textsOf(at.attachments.title)).toEqual(['Kit list', 'Weights']);
  await expect.element(at.batches).toHaveLength(1);
  expect(textsOf(at.documents.title)).toEqual(['The tent']);
  gone(at.projectDocument.root, at.handbook.root, at.journal.root);

  // A batch's file by its title, under its folder's row; the list with no match gone, its heading with it.
  await at.find.fill('weights');
  await expect.element(at.attachments.root).toHaveLength(1);
  expect(textsOf(at.headings)).toEqual(['Attachments']);
  await expect.element(at.batch.root).toBeVisible();
  expect(textsOf(at.attachments.title)).toEqual(['Weights']);
  gone(at.documents.root, at.noDocuments);

  // A file by its file name; an attachment by its item's title; a document by its state.
  await at.find.fill('kit.md');
  await expect.element(at.attachments.title).toHaveTextContent('Kit list');
  await at.find.fill('friday');
  await expect.element(at.attachments.title).toHaveTextContent('The map');
  gone(at.batches);
  await at.find.fill('unsent');
  await expect.element(at.documents.title).toHaveTextContent('The tent');
  expect(textsOf(at.headings)).toEqual(['In the timeline']);
  gone(at.attachments.root, at.noAttachments);

  // The project's own documents by their title and the line under it, the lists gone.
  await at.find.fill('journal');
  await expect.element(at.journal.root).toBeVisible();
  gone(at.projectDocument.root, at.handbook.root, at.headings, at.none);
  await at.find.fill('the camping trip');
  await expect.element(at.projectDocument.root).toBeVisible();
  gone(at.journal.root);

  await at.find.fill('no such document');
  await expect.element(at.none).toHaveTextContent('No document matches “no such document”');
  expect(getComputedStyle(at.none.element()).color).toBe(cssColour('hsl(var(--muted-foreground))'));
  gone(at.headings, at.rows);

  await userEvent.keyboard('{Escape}');
  await expect.element(at.find).toHaveValue('');
  await expect.element(at.find).toHaveFocus();
  gone(at.none);
  expect(textsOf(at.headings)).toEqual(['Attachments', 'In the timeline']);
  expect(textsOf(at.attachments.title)).toEqual(['Site notes', 'Kit list', 'Weights', 'The map']);
  expect(textsOf(at.documents.title)).toEqual(['The route', 'Campsites', 'The tent', 'Packing']);
  await expect.element(at.projectDocument.root).toBeVisible();
});

test('keeps its focus and its caret as a list is drawn again', async () => {
  const at = await documentsTab({ timeline: CAMP, projectDocument: TITLED });
  await at.find.click();
  await userEvent.keyboard('packing{ArrowLeft}{ArrowLeft}{ArrowLeft}');
  await expect.element(at.documents.title).toHaveTextContent('Packing');

  const forTwo = item({ id: 'packing-for-two', kind: 'document', title: 'Packing for two' });
  await at.redraw({ timeline: timeline([...CAMP.items, forTwo]), projectDocument: TITLED });
  await expect.element(at.documents.root).toHaveLength(2);
  expect(textsOf(at.documents.title)).toEqual(['Packing for two', 'Packing']);
  await expect.element(at.find).toHaveFocus();
  await expect.element(at.find).toHaveValue('packing');
  const { selectionStart, selectionEnd } = at.find.element() as HTMLInputElement;
  expect([selectionStart, selectionEnd]).toEqual([4, 4]);
});

test('filters a draft’s attachments, its only list', async () => {
  const unhung_attachments = [attached('Tent brands', 'tents.md', 1), attached('The route', 'route.txt', 2)];
  const at = await documentsTab({ draft: true, timeline: timeline([], { unhung_attachments }), projectDocument: { title: null } });
  await expect.element(at.attachments.root).toHaveLength(2);
  expect(textsOf(at.attachments.title)).toEqual(['The route', 'Tent brands']);

  await at.find.fill('tent');
  await expect.element(at.attachments.title).toHaveTextContent('Tent brands');
  expect(textsOf(at.headings)).toEqual(['Attachments']);
  await at.find.fill('no such document');
  await expect.element(at.none).toHaveTextContent('No document matches “no such document”');
  expect(at.headings.query()).toBeNull();
});

test('stands in a new project’s tab too, empty, over its one heading, and finds nothing there', async () => {
  const screen = await mount(
    <InProject>
      <div className="flex h-window">
        <NewPanel tab="documents" head={null} onTab={() => undefined} />
      </div>
    </InProject>,
  );
  const [find, none, noAttachments] = ['documents.find', 'documents.none', 'attachments.none'].map((name) => screen.getByTestId(`panel.${name}`));
  const headings = screen.css('h3');
  await expect.element(find!).toHaveValue('');
  expect(textsOf(headings)).toEqual(['Attachments']);

  await find!.fill('tent');
  await expect.element(none!).toHaveTextContent('No document matches “tent”');
  expect(headings.query()).toBeNull();
  expect(noAttachments!.query()).toBeNull();

  await userEvent.keyboard('{Escape}');
  await expect.element(headings).toHaveTextContent('Attachments');
  await expect.element(noAttachments!).toBeVisible();
});
