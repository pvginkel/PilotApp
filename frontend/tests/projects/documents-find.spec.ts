/**
 * The Documents tab's find field (F37.5), "Find a document", the project list's, at the tab's top,
 * its edge where a row's icon starts: it filters every row as one types, on its title and the line
 * under it but for the stamp, the project's own documents, the attachments, a batch's files on
 * their folder's row too, and the timeline's documents by their state; a list with no match goes,
 * its heading with it; where nothing matches one muted line says so; Esc clears it. A list drawn
 * again keeps the field's focus and its caret. A draft's tab and a new project's have the field too.
 */

import type { Locator } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { cssColour } from '../support/contrast';
import { makeUnique } from '../support/helpers';
import type { People } from '../support/people';
import type { Projects } from '../support/projects';

const ASKS = [
  'We go in May.\n',
  '## Which tent?\n',
  '```decision id=D1\noptions:\n  - Dome\n  - Tunnel\nrecommend: Dome\n```\n',
  '## Where do we pitch?\n',
  '```question id=Q1\ndefault: Lake Garda\n```\n',
].join('\n');

/** The titles of the rows within `rows`, in their order. */
const titles = (rows: Locator) => rows.getByTestId('panel.row.title');

/**
 * A project with a notice, an open document, one answered in part and so *Unsent*, and a review;
 * a file attached to the notice, two in one call to the answered document, and one to the review.
 */
async function placed(people: People, projects: Projects): Promise<{ id: string; name: string }> {
  const me = await people.signIn();
  const name = makeUnique('Camp');
  const id = await projects.makeWithSession({ name, members: [me.handle!] });
  const notice = await projects.place(id, { kind: 'notice', title: 'We leave on Friday', text: '# We leave on Friday\n' });
  await projects.place(id, { kind: 'document', title: 'Packing', text: ASKS });
  const tent = await projects.place(id, { kind: 'document', title: 'The tent', text: ASKS });
  const survey = await projects.place(id, { kind: 'review', title: 'Campsites', text: 'Read the campsites through.\n' });
  await projects.answer(tent, 'D1', 'Tunnel');
  await projects.attach(notice, [{ title: 'The map', filename: 'map.txt', content_type: 'text/plain', content: 'North.\n' }]);
  await projects.attach(tent, [
    { title: 'Kit list', filename: 'kit.md', content_type: 'text/markdown', content: '# Kit\n\n- Pegs\n' },
    { title: 'Weights', filename: 'weights.txt', content_type: 'text/plain', content: 'Tent: 2 kg\n' },
  ]);
  await projects.attach(survey, [{ title: 'Site notes', filename: 'sites.txt', content_type: 'text/plain', content: 'Shade by the lake.\n' }]);
  return { id, name };
}

test.describe('The Documents tab’s find field', () => {
  test('stands at the tab’s top and filters every row on its title and the line under it as one types, a list with no match gone with its heading, one muted line where nothing matches, Esc clearing it', async ({
    page,
    people,
    projects,
    timeline,
    panel,
  }) => {
    const p = await placed(people, projects);
    const read = panel.read();
    await timeline.open(p.id);
    await read;
    await panel.documentsTab.click();
    await expect(panel.projectDocument.title).toHaveText(p.name);

    await expect(panel.find).toHaveAttribute('placeholder', 'Find a document');
    await expect(panel.find).toHaveAccessibleName('Find a document');
    // 14 px under the tab bar, its edge where a row's icon starts, the project document right under it.
    const [body, field, first, icon] = await Promise.all(
      [panel.body, panel.find.locator('..'), panel.projectDocument.root, panel.projectDocument.root.locator('svg.icon')].map(
        async (locator) => (await locator.boundingBox())!,
      ),
    );
    expect(field.y - body.y).toBeCloseTo(14, 0);
    expect(field.x).toBeCloseTo(icon.x, 0);
    expect(first.y - (field.y + field.height)).toBeCloseTo(2, 0);

    // As it is typed, in any case: the batch on The tent by the item under its folder's row, both
    // its files with it, and the document by its title; the project's own documents gone.
    await panel.find.pressSequentially('TENT');
    await expect(panel.headings).toHaveText(['Attachments', 'In the timeline']);
    await expect(titles(panel.attachments)).toHaveText(['Kit list', 'Weights']);
    await expect(panel.batches).toHaveCount(1);
    await expect(titles(panel.documents)).toHaveText(['The tent']);
    for (const row of [panel.projectDocument, panel.handbook, panel.journal]) await expect(row.root).toHaveCount(0);

    // A batch's file by its title, under its folder's row; the list with no match gone, its heading with it.
    await panel.find.fill('weights');
    await expect(panel.headings).toHaveText(['Attachments']);
    await expect(panel.batches.getByTestId('panel.batch.head')).toBeVisible();
    await expect(titles(panel.attachments)).toHaveText(['Weights']);
    await expect(panel.documents).toHaveCount(0);
    await expect(panel.noDocuments).toHaveCount(0);

    // A file by its file name; an attachment by its item's title; a document by its state.
    await panel.find.fill('kit.md');
    await expect(titles(panel.attachments)).toHaveText(['Kit list']);
    await panel.find.fill('friday');
    await expect(titles(panel.attachments)).toHaveText(['The map']);
    await expect(panel.batches).toHaveCount(0);
    await panel.find.fill('unsent');
    await expect(panel.headings).toHaveText(['In the timeline']);
    await expect(titles(panel.documents)).toHaveText(['The tent']);
    await expect(panel.attachments).toHaveCount(0);
    await expect(panel.noAttachments).toHaveCount(0);

    // The project's own documents by their title and the line under it, the lists gone.
    await panel.find.fill('journal');
    await expect(panel.journal.root).toBeVisible();
    await expect(panel.projectDocument.root).toHaveCount(0);
    await expect(panel.handbook.root).toHaveCount(0);
    await expect(panel.headings).toHaveCount(0);
    await expect(panel.none).toHaveCount(0);
    await panel.find.fill(p.name);
    await expect(panel.projectDocument.root).toBeVisible();
    await expect(panel.journal.root).toHaveCount(0);

    await panel.find.fill('no such document');
    await expect(panel.none).toHaveText('No document matches “no such document”');
    await expect(panel.none).toHaveCSS('color', await cssColour(page, 'hsl(var(--muted-foreground))'));
    await expect(panel.headings).toHaveCount(0);
    await expect(panel.body.locator('.doc-row')).toHaveCount(0);

    await panel.find.press('Escape');
    await expect(panel.find).toHaveValue('');
    await expect(panel.find).toBeFocused();
    await expect(panel.none).toHaveCount(0);
    await expect(panel.headings).toHaveText(['Attachments', 'In the timeline']);
    await expect(titles(panel.attachments)).toHaveText(['Site notes', 'Kit list', 'Weights', 'The map']);
    await expect(titles(panel.documents)).toHaveText(['Campsites', 'The tent', 'Packing']);
    await expect(panel.projectDocument.root).toBeVisible();
  });

  test('keeps its focus and its caret as a list is drawn again', async ({ people, projects, timeline, panel }) => {
    const p = await placed(people, projects);
    const read = panel.read();
    await timeline.open(p.id);
    await read;
    await panel.documentsTab.click();

    await panel.find.pressSequentially('packing');
    for (let press = 0; press < 3; press += 1) await panel.find.press('ArrowLeft');
    await expect(titles(panel.documents)).toHaveText(['Packing']);

    await projects.place(p.id, { kind: 'document', title: 'Packing for two', text: ASKS });
    await expect(titles(panel.documents)).toHaveText(['Packing for two', 'Packing']);
    await expect(panel.find).toBeFocused();
    await expect(panel.find).toHaveValue('packing');
    expect(await panel.find.evaluate((input: HTMLInputElement) => [input.selectionStart, input.selectionEnd])).toEqual([4, 4]);
  });

  test('filters a draft’s attachments, its only list; a new project’s tab has the field too', async ({ people, projects, projectHead, projectList, panel }) => {
    const me = await people.signIn();
    const { id } = await projects.makeDraft({ members: [me.handle!] });
    await projects.attachToDraft(id, [{ title: 'Tent brands', filename: 'tents.md', content_type: 'text/markdown', content: '# Tents\n' }]);
    await projects.attachToDraft(id, [{ title: 'The route', filename: 'route.txt', content_type: 'text/plain', content: 'North.\n' }]);

    await projectHead.open(id);
    await panel.documentsTab.click();
    await expect(titles(panel.attachments)).toHaveText(['The route', 'Tent brands']);
    await panel.find.fill('tent');
    await expect(panel.headings).toHaveText(['Attachments']);
    await expect(titles(panel.attachments)).toHaveText(['Tent brands']);
    await panel.find.fill('no such document');
    await expect(panel.headings).toHaveCount(0);
    await expect(panel.none).toHaveText('No document matches “no such document”');

    await projectList.newProject.click();
    await panel.documentsTab.click();
    await expect(panel.find).toHaveValue('');
    await expect(panel.headings).toHaveText(['Attachments']);
    await panel.find.fill('tent');
    await expect(panel.headings).toHaveCount(0);
    await expect(panel.noAttachments).toHaveCount(0);
    await expect(panel.none).toHaveText('No document matches “tent”');
    await panel.find.press('Escape');
    await expect(panel.headings).toHaveText(['Attachments']);
    await expect(panel.noAttachments).toBeVisible();
  });
});
