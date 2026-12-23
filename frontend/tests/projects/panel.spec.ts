/**
 * The side panel (F38.1) and its Documents tab (F37). It has the Chat tab, first and the one it
 * opens on until the person picks another (tests/chat/chat-tab/chat-tab.spec.ts), and the Documents tab with
 * its count; the Documents tab lists the project document first, right under its find field
 * (documents-find.spec.ts), and the handbook under it and the journal under that, then the attachments newest first, the files of one call under their folder,
 * then the timeline's documents and reviews newest first with Open, *Unsent* or Done and their
 * stamp, each opening in its tab at its address. Off a phone it is always open, with no cross and
 * nothing in the head toggling it (F2.3), each project's on the tab it was left on, kept in the
 * browser, and whether it is open kept no more (F1.6, F133); on a wide window and at the narrow
 * width alike, it stands beside the timeline and the tab showing, nothing over it, and Esc never
 * closes it, nor going to an item (F98.1, F98.2); on a phone its tabs are among the tabs at the
 * bottom (tests/projects/phone-tabs.spec.ts). Off a phone its divider is dragged, or moved by the
 * arrow keys, the width kept in the browser, every project's in pixels from 420 px and every
 * draft's as a share of the window from half, the one apart from the other, and held within its
 * bounds at every width, 744 px included, where they meet (R12). The tab's lists wait on its read, the timeline's and
 * the project document's: nothing under the headings while it is on its way, the project
 * document's row "Project document" until its title is read, and "The documents did not load" in
 * the lists' place where a read fails (F113).
 */

import { randomUUID } from 'node:crypto';
import type { Locator } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { expectConsoleError, makeUnique, waitForUiState } from '../support/helpers';
import { slowNetwork } from '../support/network';
import { documentAddress, projectDocumentAddress, PROJECT_DOCUMENT_ICONS } from '../support/page-objects/overlay-page';
import { isOnTop } from '../support/page-objects/panel-page';
import { addressOf, attachmentAddress } from '../support/page-objects/timeline-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';

const ZONE = 'Europe/Amsterdam';
test.use({ timezoneId: ZONE });
const stamp = (at: string) =>
  new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short', timeZone: ZONE }).format(new Date(at));

const ASKS = [
  'We go in May.\n',
  '## Which tent?\n',
  '```decision id=D1\noptions:\n  - Dome\n  - Tunnel\nrecommend: Dome\n```\n',
  '## Where do we pitch?\n',
  '```question id=Q1\ndefault: Lake Garda\n```\n',
].join('\n');
const SETTLED = [
  '## Which tent?\n',
  '```decision id=D1\noptions:\n  - Dome\n  - Tunnel\nanswer: Dome\nby: agent\nat: 2026-10-20T09:00:00Z\n```\n',
  '## Where do we pitch?\n',
  '```question id=Q1\nanswer: Lake Garda\nby: agent\nat: 2026-10-20T09:00:00Z\n```\n',
].join('\n');

interface Placed {
  id: string;
  name: string;
  notice: string;
  packing: string;
  tent: string;
  survey: string;
  route: string;
  map: string;
  kit: string;
  weights: string;
  photos: string;
}

/**
 * A project with a notice, two open documents, the second answered in part, a review and a
 * document Pilot settled and marked Done, in that order; then a file attached to the notice, two
 * in one call to the answered document, and one to the review.
 */
async function placed(people: People, projects: Projects): Promise<Placed> {
  const me = await people.signIn();
  const name = makeUnique('Panel');
  const id = await projects.makeWithSession({ name, members: [me.handle!] });
  const notice = await projects.place(id, { kind: 'notice', title: 'We leave on Friday', text: '# We leave on Friday\n' });
  const packing = await projects.place(id, { kind: 'document', title: 'Packing', text: ASKS });
  const tent = await projects.place(id, { kind: 'document', title: 'The tent', text: ASKS });
  const survey = await projects.place(id, { kind: 'review', title: 'Campsites', text: 'Read the campsites through.\n' });
  const route = await projects.place(id, { kind: 'document', title: 'The route', text: SETTLED });
  await projects.doneByPilot(route);
  await projects.answer(tent, 'D1', 'Tunnel');
  const [map] = await projects.attach(notice, [{ title: 'The map', filename: 'map.txt', content_type: 'text/plain', content: 'North.\n' }]);
  const [kit, weights] = await projects.attach(tent, [
    { title: 'Kit list', filename: 'kit.md', content_type: 'text/markdown', content: '# Kit\n\n- Pegs\n' },
    { title: 'Weights', filename: 'weights.txt', content_type: 'text/plain', content: 'Tent: 2 kg\n' },
  ]);
  const [photos] = await projects.attach(survey, [
    { title: 'Site notes', filename: 'sites.txt', content_type: 'text/plain', content: 'Shade by the lake.\n' },
  ]);
  return { id, name, notice, packing, tent, survey, route, map, kit, weights, photos };
}

test.describe('The side panel on a wide window', () => {
  test('stands open beside the timeline from the start, on its Chat tab, its head lined up with the project’s; its Documents tab, the second, carries the count and lists the project document, the attachments newest first, the files of one call under their folder, and the timeline’s documents and reviews newest first with their state and stamp', async ({
    page,
    people,
    projects,
    projectHead,
    timeline,
    panel,
  }) => {
    const p = await placed(people, projects);
    const read = panel.read();
    await timeline.open(p.id);
    await read;
    const { items } = await projects.timeline(p.id);
    const itemOf = (id: string) => items.find((item) => item.id === id)!;
    const attachmentOf = (item: string, id: string) => itemOf(item).attachments.find((attachment) => attachment.id === id)!;

    await expect(panel.root).toBeVisible();
    await expect(panel.head.getByRole('tab')).toHaveText(['Chat', /^Documents/]);
    await expect(panel.documentsTab).toHaveAttribute('aria-selected', 'false');
    await expect(panel.count).toHaveText('8');
    await panel.documentsTab.click();
    await expect(panel.documentsTab).toHaveAttribute('aria-selected', 'true');

    await expect(panel.projectDocument.title).toHaveText(p.name);
    await expect(panel.projectDocument.sub).toHaveText('Project document');
    await expect(panel.handbook.title).toHaveText('Handbook');
    await expect(panel.handbook.sub).toHaveText('Handbook');
    await expect(panel.journal.title).toHaveText('Journal');
    await expect(panel.journal.sub).toHaveText('Journal');
    await expect(panel.headings).toHaveText(['Attachments', 'In the timeline']);
    // The project document right under the find field (documents-find.spec.ts), the handbook right under it, the journal right under that, the first heading 14px under it.
    const [field, first, handbook, journal, heading] = await Promise.all(
      [panel.find.locator('..'), panel.projectDocument.root, panel.handbook.root, panel.journal.root, panel.headings.first()].map(
        async (locator) => (await locator.boundingBox())!,
      ),
    );
    expect(first.y - (field.y + field.height)).toBeCloseTo(2, 0);
    expect(handbook.y).toBeCloseTo(first.y + first.height, 0);
    expect(journal.y).toBeCloseTo(handbook.y + handbook.height, 0);
    expect(heading.y - (journal.y + journal.height)).toBeCloseTo(14, 0);

    await expect(panel.attachments.getByTestId('panel.row.title')).toHaveText(['Site notes', 'Kit list', 'Weights', 'The map']);
    await expect(panel.attachment(p.photos).sub).toHaveText(`Campsites · ${stamp(attachmentOf(p.survey, p.photos).copied_at)}`);
    await expect(panel.attachment(p.map).sub).toHaveText(`We leave on Friday · ${stamp(attachmentOf(p.notice, p.map).copied_at)}`);
    await expect(panel.batches).toHaveCount(1);
    const batch = panel.batch(attachmentOf(p.tent, p.kit).batch);
    await expect(batch.head.title).toHaveText('Invented');
    await expect(batch.head.sub).toHaveText(`The tent · ${stamp(attachmentOf(p.tent, p.kit).copied_at)}`);
    await expect(batch.files.getByTestId('panel.row.title')).toHaveText(['Kit list', 'Weights']);
    await expect(batch.files.getByTestId('panel.row.sub')).toHaveText(['kit.md', 'weights.txt']);

    await expect(panel.documents.getByTestId('panel.row.title')).toHaveText(['The route', 'Campsites', 'The tent', 'Packing']);
    const states = { [p.route]: 'Done', [p.survey]: 'Open', [p.tent]: 'Unsent', [p.packing]: 'Open' };
    for (const [item, state] of Object.entries(states)) {
      await expect(panel.document(item).sub).toHaveText(`${state} · ${stamp(itemOf(item).created_at)}`);
      await expect(panel.document(item).root).toHaveAttribute('data-state', state.toLowerCase());
    }

    const viewport = page.viewportSize()!;
    const [side, feed, head, panelHead] = await Promise.all(
      [panel.root, timeline.root, projectHead.root, panel.head].map(async (locator) => (await locator.boundingBox())!),
    );
    expect(side.width).toBeCloseTo(420, 0);
    expect(side.x + side.width).toBeCloseTo(viewport.width, 0);
    expect(feed.x + feed.width).toBeLessThanOrEqual(side.x + 1);
    expect(head.x + head.width).toBeLessThanOrEqual(side.x + 1);
    expect(panelHead.y).toBeCloseTo(head.y, 0);
    expect(panelHead.height).toBeCloseTo(head.height, 0);
  });

  test('a row opens in its tab at its address, to the panel’s left; its tab’s cross and Close all close the tabs, Esc neither a tab nor the panel', { tag: '@core' }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    docTabs,
    panel,
  }) => {
    const p = await placed(people, projects);
    await timeline.open(p.id);
    await panel.documentsTab.click();

    await panel.projectDocument.root.click();
    await expect(page).toHaveURL(projectDocumentAddress(p.id));
    await expect(overlay.icon).toHaveClass(PROJECT_DOCUMENT_ICONS.project);
    const [sheet, side] = await Promise.all([overlay.root.boundingBox(), panel.root.boundingBox()]);
    expect(sheet!.x + sheet!.width).toBeCloseTo(side!.x, 0);
    expect(await isOnTop(panel.root)).toBe(true);
    await page.keyboard.press('Escape');
    await expect(overlay.root).toBeVisible();
    await expect(page).toHaveURL(projectDocumentAddress(p.id));
    await expect(panel.root).toBeVisible();

    await panel.attachment(p.map).root.click();
    await expect(page).toHaveURL(await projects.linkAt(attachmentAddress(p.id, p.notice, p.map)));
    await expect(overlay.title).toHaveText('The map');
    await expect(overlay.attachment.text).toHaveText('North.');
    await docTabs.attachment(p.map).close.click();
    await expect(overlay.icon).toHaveClass(PROJECT_DOCUMENT_ICONS.project);
    await expect(panel.root).toBeVisible();

    await panel.document(p.tent).root.click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(p.id, p.tent)));
    await expect(overlay.title).toHaveText('The tent');
    await panel.document(p.survey).root.click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(p.id, p.survey)));
    await expect(overlay.title).toHaveText('Campsites');
    // The panel's tab chosen beside the tab: Esc closes neither.
    await panel.documentsTab.click();
    await page.keyboard.press('Escape');
    await expect(overlay.title).toHaveText('Campsites');
    await expect(panel.root).toBeVisible();

    await docTabs.closeAll.click();
    await expect(overlay.root).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(p.id));
    await expect(panel.root).toBeVisible();
  });

  test('has no cross, and the head nothing that toggles it: it stands on every project, each on the tab it was left on, kept in the browser, one not opened before on its Chat tab, one kept closed open', async ({
    page,
    people,
    projects,
    projectHead,
    projectList,
    timeline,
    panel,
    chat,
  }) => {
    const me = await people.signIn();
    const oneName = makeUnique('Kept');
    const one = await projects.makeWithSession({ name: oneName, members: [me.handle!] });
    const otherName = makeUnique('Default');
    const other = await projects.makeWithSession({ name: otherName, members: [me.handle!] });
    await timeline.open(one);

    await expect(panel.head.getByRole('button')).toHaveCount(0);
    expect(await projectHead.controls()).toEqual(['project.autopilot', 'project.step', 'project.menu.button']);
    await expect(panel.count).toHaveCount(0);
    await panel.documentsTab.click();
    await expect(panel.documentsTab).toHaveAttribute('aria-selected', 'true');
    await expect(panel.noAttachments).toHaveText('None yet. A session attaches reader’s material here: a design, a survey, a log.');
    await expect(panel.noDocuments).toHaveText('None yet.');
    await expect(panel.projectDocument.title).toHaveText(oneName);

    await projectList.tab(otherName).click();
    await expect(page).toHaveURL(projectAddress(other));
    await expect(projectHead.name).toHaveText(otherName);
    await expect(chat.tab).toHaveAttribute('aria-selected', 'true');
    await projectList.tab(oneName).click();
    await expect(page).toHaveURL(projectAddress(one));
    await expect(projectHead.name).toHaveText(oneName);
    await expect(panel.documentsTab).toHaveAttribute('aria-selected', 'true');

    await timeline.open(one);
    await expect(projectHead.name).toHaveText(oneName);
    await expect(panel.documentsTab).toHaveAttribute('aria-selected', 'true');
    const kept = () => page.evaluate(() => (JSON.parse(localStorage.getItem('pilot')!) as { panels: Record<string, unknown> }).panels);
    expect((await kept())[one]).toEqual({ tab: 'documents' });
    expect((await kept())[other]).toBeUndefined();

    // Whether a panel is open is kept no more: one kept closed stands open, on the tab it was left on.
    await page.evaluate((id) => {
      const saved = JSON.parse(localStorage.getItem('pilot')!) as { panels: Record<string, unknown> };
      saved.panels[id] = { open: false, tab: 'documents' };
      localStorage.setItem('pilot', JSON.stringify(saved));
    }, other);
    await timeline.open(other);
    await expect(projectHead.name).toHaveText(otherName);
    await expect(panel.root).toBeVisible();
    await expect(panel.documentsTab).toHaveAttribute('aria-selected', 'true');
    expect((await kept())[other]).toEqual({ tab: 'documents' });
  });

  test('stands only once the project’s head is read: not at an address naming no project', async ({ page, people, panel }) => {
    await people.signIn();
    await page.goto(`/projects/${randomUUID()}`);
    await waitForUiState(page, 'project.head', 'ready');
    await expect(panel.root).toHaveCount(0);
  });
});

test.describe('The Documents tab’s read', () => {
  test('draws nothing under its headings while it is on its way, the project document’s row named “Project document” until its title is read; then “None yet.” under each list read empty', async ({
    page,
    people,
    projects,
    projectHead,
    projectList,
    timeline,
    panel,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Pending');
    const id = await projects.makeWithSession({ name, members: [me.handle!] });
    const otherName = makeUnique('Elsewhere');
    const other = await projects.makeWithSession({ name: otherName, members: [me.handle!] });
    // Left on the tab, and the page opened afresh on another project: none of the project's reads
    // has landed in it as the project is gone to from the list, and the tab's go out as it stands.
    await timeline.open(id);
    await panel.documentsTab.click();
    await expect(panel.projectDocument.title).toHaveText(name);
    await timeline.open(other);

    const restore = await slowNetwork(page, 1_000);
    const read = panel.read();
    await projectList.tab(name).click();
    await expect(projectHead.name).toHaveText(name);
    await expect(panel.documentsTab).toHaveAttribute('aria-selected', 'true');
    await expect(panel.headings).toHaveText(['Attachments', 'In the timeline']);
    await expect(panel.projectDocument.title).toHaveText('Project document');
    await expect(panel.projectDocument.sub).toHaveText('Project document');
    await expect(panel.noAttachments).toHaveCount(0);
    await expect(panel.noDocuments).toHaveCount(0);
    await expect(panel.failed).toHaveCount(0);

    await read;
    await restore();
    await expect(panel.projectDocument.title).toHaveText(name);
    await expect(panel.noAttachments).toHaveText('None yet. A session attaches reader’s material here: a design, a survey, a log.');
    await expect(panel.noDocuments).toHaveText('None yet.');
    await expect(panel.failed).toHaveCount(0);
  });

  test('says “The documents did not load” in the lists’ place where a read fails, the rows above them as last read, and draws the lists once a later read lands', async ({
    page,
    auth,
    people,
    projects,
    timeline,
    panel,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Failed');
    const id = await projects.makeWithSession({ name, members: [me.handle!] });
    await projects.place(id, { kind: 'document', title: 'Packing', text: 'We pack light.\n' });
    await timeline.open(id);
    await panel.documentsTab.click();
    await expect(panel.documents.getByTestId('panel.row.title')).toHaveText(['Packing']);

    // The browser's session now lacks the editor role, and the API refuses the tab's next read.
    await expectConsoleError(page, /403/);
    await auth.createSession({ name: 'Test Person', roles: [] });
    await timeline.refocus();
    await expect(panel.failed).toHaveText('The documents did not load.');
    await expect(panel.headings).toHaveCount(0);
    await expect(panel.documents).toHaveCount(0);
    await expect(panel.noAttachments).toHaveCount(0);
    await expect(panel.projectDocument.title).toHaveText(name);
    await expect(panel.count).toHaveCount(0);

    await people.firstSignIn();
    await timeline.refocus();
    await expect(panel.failed).toHaveCount(0);
    await expect(panel.projectDocument.title).toHaveText(name);
    await expect(panel.headings).toHaveText(['Attachments', 'In the timeline']);
    await expect(panel.documents.getByTestId('panel.row.title')).toHaveText(['Packing']);
    await expect(panel.count).toHaveText('1');
  });
});

test.describe('The side panel at the narrow width', () => {
  test.use({ viewport: { width: 1100, height: 800 } });

  test('stands open from the start beside the timeline, at 744 px, held in to 320 px there, and 1199 px too, its head lined up with the project’s; a row opens in its tab to its left, nothing over the panel, Esc closing neither, nor going to an item', async ({
    page,
    people,
    projects,
    projectHead,
    timeline,
    overlay,
    docTabs,
    panel,
  }) => {
    const p = await placed(people, projects);
    await timeline.open(p.id);
    await expect(panel.root).toBeVisible();
    const beside = async (width: number, wide = 420) => {
      const [side, feed, head, panelHead] = await Promise.all(
        [panel.root, timeline.root, projectHead.root, panel.head].map(async (locator) => (await locator.boundingBox())!),
      );
      expect(side.width).toBeCloseTo(wide, 0);
      expect(side.x + side.width).toBeCloseTo(width, 0);
      expect(feed.x + feed.width).toBeLessThanOrEqual(side.x + 1);
      expect(head.x + head.width).toBeLessThanOrEqual(side.x + 1);
      expect(panelHead.y).toBeCloseTo(head.y, 0);
      expect(panelHead.height).toBeCloseTo(head.height, 0);
    };
    await beside(1100);
    await page.keyboard.press('Escape');
    await expect(panel.root).toBeVisible();

    await panel.documentsTab.click();
    await panel.document(p.tent).root.click();
    await expect(overlay.title).toHaveText('The tent');
    const [sheet, side] = await Promise.all([overlay.root.boundingBox(), panel.root.boundingBox()]);
    expect(sheet!.x + sheet!.width).toBeCloseTo(side!.x, 0);
    expect(await isOnTop(overlay.root)).toBe(true);
    expect(await isOnTop(panel.root)).toBe(true);
    await expect(panel.root).not.toHaveAttribute('inert');
    await panel.document(p.packing).root.click();
    await expect(overlay.title).toHaveText('Packing');
    await page.keyboard.press('Escape');
    await expect(overlay.title).toHaveText('Packing');
    await expect(panel.root).toBeVisible();
    await docTabs.closeAll.click();
    await expect(overlay.root).toHaveCount(0);
    await expect(panel.root).toBeVisible();

    await timeline.openAt(p.id, p.notice);
    await expect(page).toHaveURL(await projects.linkAt(addressOf(p.id, p.notice)));
    await expect(panel.root).toBeVisible();
    for (const [width, wide] of [
      [744, 320],
      [1199, 420],
    ] as const) {
      await page.setViewportSize({ width, height: 800 });
      await expect.poll(async () => (await panel.root.boundingBox())!.x).toBeCloseTo(width - wide, 0);
      await beside(width, wide);
      // Nothing runs past the window.
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    }
  });
});

test.describe('The side panel’s width', () => {
  test.use({ viewport: { width: 1600, height: 800 } });

  test('a project’s is dragged at its divider from 420 px, a document’s tab and the timeline beside it, and kept in pixels, every project’s, after a reload too; a draft’s apart from it, half the window, kept as a share of it', async ({
    page,
    people,
    projects,
    projectHead,
    timeline,
    overlay,
    panel,
    definitionChat,
  }) => {
    const me = await people.signIn();
    const one = await projects.makeWithSession({ name: makeUnique('Width'), members: [me.handle!] });
    const other = await projects.make({ name: makeUnique('Width'), members: [me.handle!] });
    const { id: draft } = await projects.makeDraft({ members: [me.handle!] });
    const packing = await projects.place(one, { kind: 'document', title: 'Packing', text: ASKS });
    const besideIt = async (left: Locator, width: number, viewport: number) => {
      const [side, beside] = await Promise.all([panel.root.boundingBox(), left.boundingBox()]);
      expect(side!.width).toBeCloseTo(width, 0);
      expect(side!.x + side!.width).toBeCloseTo(viewport, 0);
      expect(beside!.x + beside!.width).toBeLessThanOrEqual(side!.x + 1);
    };

    await timeline.open(one);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '420');
    await besideIt(timeline.root, 420, 1600);
    await panel.drag(-60);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '480');
    await besideIt(timeline.root, 480, 1600);
    await page.goto(documentAddress(one, packing));
    await expect(overlay.title).toHaveText('Packing');
    const [sheet, side] = await Promise.all([overlay.root.boundingBox(), panel.root.boundingBox()]);
    expect(sheet!.x + sheet!.width).toBeCloseTo(side!.x, 0);

    await page.reload();
    await waitForUiState(page, 'project.head', 'ready');
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '480');
    await timeline.open(other);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '480');

    await projectHead.open(draft);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '800');
    await besideIt(definitionChat.root, 800, 1600);
    // Across the Draft tab's text, selecting none of it.
    await panel.drag(200, panel.draft.empty);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '600');
    expect(await page.evaluate(() => window.getSelection()!.toString())).toBe('');
    // A share of the window: three eighths of it on another.
    await page.setViewportSize({ width: 1240, height: 800 });
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '465');
    await besideIt(definitionChat.root, 465, 1240);
    await timeline.open(one);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '480');
    await besideIt(timeline.root, 480, 1240);
  });

  test('stands no narrower than 320 px and leaves 440 px to its left at every width off a phone that holds both, held at 320 px where one does not, 744 px included, a width held in for want of room kept as it was; the arrow keys move it; a phone has no divider', async ({
    page,
    people,
    projects,
    shell,
    panel,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Bounds'), members: [me.handle!] });
    const left = async () => (await panel.root.boundingBox())!.x - (await shell.centre.boundingBox())!.x;
    await page.setViewportSize({ width: 1300, height: 800 });
    await timeline.open(id);

    await panel.drag(300);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '320');
    await expect(panel.divider).toHaveAttribute('aria-valuemin', '320');
    expect(await panel.width()).toBeCloseTo(320, 0);
    // The centre is the window less the project list's 300 px, the lists' width until set.
    await panel.drag(-700);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '560');
    await expect(panel.divider).toHaveAttribute('aria-valuemax', '560');
    expect(await left()).toBeCloseTo(440, 0);

    // The narrow width gives the centre the whole window; at 744 px it holds no 440 px beside the
    // panel's 320, and the panel stands at its least, its bounds meeting there.
    await page.setViewportSize({ width: 744, height: 800 });
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '320');
    await expect(panel.divider).toHaveAttribute('aria-valuemax', '320');
    expect(await left()).toBeCloseTo(424, 0);
    await panel.drag(0);
    await page.setViewportSize({ width: 1600, height: 800 });
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '560');
    expect(await panel.width()).toBeCloseTo(560, 0);

    await panel.divider.focus();
    await page.keyboard.press('ArrowLeft');
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '576');
    await page.keyboard.press('ArrowRight');
    await page.keyboard.press('ArrowRight');
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '544');
    await page.reload();
    await waitForUiState(page, 'project.head', 'ready');
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '544');

    await page.setViewportSize({ width: 400, height: 800 });
    await expect(panel.divider).toHaveCount(0);
  });
});
