/**
 * The side panel (F38.1) and its Documents tab (F37) on the real page. It has the Chat tab, first and
 * the one it opens on until the person picks another (what it shows, tests/chat/chat-tab/), and the
 * Documents tab with its count, whose lists come of the timeline and fill live: the attachments, the
 * files of one call under their folder, then the timeline's documents and reviews, each opening in its
 * tab at its address. Off a phone it is always open, with no cross and nothing in the head toggling it
 * (F2.3), each project's on the tab it was left on, kept in the browser (F1.6, F133); on a wide window
 * and at the narrow width alike it stands beside the timeline and the tab showing, its head lined up
 * with the project's, and Esc never closes it, nor going to an item (F98.1, F98.2); on a phone its tabs
 * are among the tabs at the bottom (tests/projects/phone-tabs.spec.ts). Off a phone its divider is
 * dragged, the width kept in the browser, every project's in pixels from 420 px and every draft's as a
 * share of the window from half, the one apart from the other (R12). "The documents did not load"
 * stands in the lists' place where a read fails (F113). Its rows, its find field, its frame and its
 * widths by what they are given are the unit tests' beside src/components/panel/.
 */

import { randomUUID } from 'node:crypto';
import type { Locator } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { expectConsoleError, makeUnique, waitForUiState } from '../support/helpers';
import { documentAddress, projectDocumentAddress, PROJECT_DOCUMENT_ICONS } from '../support/page-objects/overlay-page';
import { isOnTop } from '../support/page-objects/panel-page';
import { attachmentAddress } from '../support/page-objects/timeline-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';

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
  notice: string;
  tent: string;
  survey: string;
  map: string;
}

/**
 * A project with a notice, two open documents, the second answered in part, a review and a
 * document Pilot settled and marked Done, in that order; then a file attached to the notice, two
 * in one call to the answered document, and one to the review.
 */
async function placed(people: People, projects: Projects): Promise<Placed> {
  const me = await people.signIn();
  const id = await projects.makeWithSession({ name: makeUnique('Panel'), members: [me.handle!] });
  const notice = await projects.place(id, { kind: 'notice', title: 'We leave on Friday', text: '# We leave on Friday\n' });
  await projects.place(id, { kind: 'document', title: 'Packing', text: ASKS });
  const tent = await projects.place(id, { kind: 'document', title: 'The tent', text: ASKS });
  const survey = await projects.place(id, { kind: 'review', title: 'Campsites', text: 'Read the campsites through.\n' });
  const route = await projects.place(id, { kind: 'document', title: 'The route', text: SETTLED });
  await projects.doneByPilot(route);
  await projects.answer(tent, 'D1', 'Tunnel');
  const [map] = await projects.attach(notice, [{ title: 'The map', filename: 'map.txt', content_type: 'text/plain', content: 'North.\n' }]);
  await projects.attach(tent, [
    { title: 'Kit list', filename: 'kit.md', content_type: 'text/markdown', content: '# Kit\n\n- Pegs\n' },
    { title: 'Weights', filename: 'weights.txt', content_type: 'text/plain', content: 'Tent: 2 kg\n' },
  ]);
  await projects.attach(survey, [{ title: 'Site notes', filename: 'sites.txt', content_type: 'text/plain', content: 'Shade by the lake.\n' }]);
  return { id, notice, tent, survey, map };
}

test.describe('The side panel on a wide window', () => {
  test('a row opens in its tab at its address, to the panel’s left; its tab’s cross and Close all close the tabs, Esc neither a tab nor the panel', { tag: ['@core', '@flow'] }, async ({
    page,
    people,
    projects,
    projectHead,
    timeline,
    overlay,
    docTabs,
    panel,
    deploymentSse,
  }) => {
    const p = await placed(people, projects);
    await timeline.open(p.id);
    await deploymentSse.ensureConnected();
    await panel.documentsTab.click();

    // The lists as the timeline gives them, each call's files, their folder and an answer not sent among them.
    const titles = (rows: Locator) => rows.getByTestId('panel.row.title');
    await expect(panel.count).toHaveText('8');
    await expect(titles(panel.attachments)).toHaveText(['Site notes', 'Kit list', 'Weights', 'The map']);
    await expect(titles(panel.batches.getByTestId('panel.batch.head'))).toHaveText('Invented');
    await expect(titles(panel.documents)).toHaveText(['The route', 'Campsites', 'The tent', 'Packing']);
    await expect(panel.document(p.tent).root).toHaveAttribute('data-state', 'unsent');
    // A document placed meanwhile comes in live, the find field left as it stands.
    await panel.find.fill('the');
    await projects.place(p.id, { kind: 'document', title: 'The stove', text: ASKS });
    await expect(titles(panel.documents)).toHaveText(['The stove', 'The route', 'The tent']);
    await expect(panel.count).toHaveText('9');
    await expect(panel.find).toBeFocused();
    await expect(panel.find).toHaveValue('the');
    await panel.find.press('Escape');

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

    // At the narrow width, gone to an item, it stands beside the timeline too, its head lined up
    // with the project's as it stands there, and nothing runs past the window.
    await page.setViewportSize({ width: 744, height: 800 });
    await timeline.openAt(p.id, p.notice);
    await expect.poll(async () => (await panel.root.boundingBox())!.x).toBeCloseTo(744 - 320, 0);
    const [head, panelHead, feed] = await Promise.all([projectHead.root, panel.head, timeline.root].map(async (each) => (await each.boundingBox())!));
    expect(panelHead.y).toBeCloseTo(head.y, 0);
    expect(panelHead.height).toBeCloseTo(head.height, 0);
    expect(feed.x + feed.width).toBeLessThanOrEqual(744 - 320 + 1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(744);
  });

  test('has no cross, and the head nothing that toggles it: it stands on every project, each on the tab it was left on, kept in the browser, one not opened before on its Chat tab', { tag: '@persist' }, async ({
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
    await panel.documentsTab.click();
    await expect(panel.documentsTab).toHaveAttribute('aria-selected', 'true');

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
  });

  test('stands only once the project’s head is read: not at an address naming no project', { tag: '@wire' }, async ({ page, people, panel }) => {
    await people.signIn();
    await page.goto(`/projects/${randomUUID()}`);
    await waitForUiState(page, 'project.head', 'ready');
    await expect(panel.root).toHaveCount(0);
  });
});

test.describe('The Documents tab’s read', () => {
  test('says “The documents did not load” in the lists’ place where a read fails, the rows above them as last read, and draws the lists once a later read lands', { tag: '@wire' }, async ({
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

test.describe('The side panel’s width', () => {
  test.use({ viewport: { width: 1600, height: 800 } });

  test('a project’s is dragged at its divider from 420 px and kept in pixels, every project’s, after a reload too; a draft’s apart from it, half the window', { tag: '@persist' }, async ({
    page,
    people,
    projects,
    projectHead,
    timeline,
    panel,
    definitionChat,
  }) => {
    const me = await people.signIn();
    const one = await projects.makeWithSession({ name: makeUnique('Width'), members: [me.handle!] });
    const other = await projects.make({ name: makeUnique('Width'), members: [me.handle!] });
    const { id: draft } = await projects.makeDraft({ members: [me.handle!] });

    await timeline.open(one);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '420');
    await panel.drag(-60);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '480');
    const besideIt = async (left: Locator, width: number) => {
      const [side, beside] = await Promise.all([panel.root.boundingBox(), left.boundingBox()]);
      expect(side!.width).toBeCloseTo(width, 0);
      expect(beside!.x + beside!.width).toBeLessThanOrEqual(side!.x + 1);
    };
    await besideIt(timeline.root, 480);

    await page.reload();
    await waitForUiState(page, 'project.head', 'ready');
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '480');
    await timeline.open(other);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '480');

    await projectHead.open(draft);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '800');
    await besideIt(definitionChat.root, 800);
    await panel.drag(200);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '600');
    await timeline.open(one);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '480');
    await projectHead.open(draft);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '600');
  });
});
