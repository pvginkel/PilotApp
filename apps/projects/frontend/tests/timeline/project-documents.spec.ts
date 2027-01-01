/**
 * The project's handbook (F129.4), its journal (F169.4) and its project document, `project.md` (F37.4),
 * in the app, each at its own address in its tab in the project's timeline's place (F97): the
 * handbook opened from its row in the side panel's Documents, as it was saved; a draft has none
 * (F129.2); "The document did not load" for a read that fails (F113). A save shows live as it lands,
 * Pilot's dots with it until the turn ends (F35), the project document's renaming the project, and
 * once a stream that went down comes back up. A link in either to the project's attached material,
 * by its path in the project's folder, opens the attachment where it hangs in a tab of its own,
 * adding no entry, closing it showing the tab before; on a phone a view pushed over the document's,
 * Back showing the document where it was read (F29.3), at its end where it reads shorter by then
 * (src/components/overlay/overlay.browser.test.tsx). What each draws, its asks among it, is
 * read-only-overlay.browser.test.tsx's there, its links material-link.browser.test.tsx's, and the
 * rows in Documents src/components/panel/documents-list.browser.test.tsx's.
 */

import { randomUUID } from 'node:crypto';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { historyLength } from '../support/history';
import { handbookAddress, projectDocumentAddress } from '../support/page-objects/overlay-page';
import { attachmentAddress } from '../support/page-objects/timeline-page';
import { projectAddress, type AttachedFile, type Projects } from '../support/projects';

const HANDBOOK = '# How we travel\n\nHow the trip is planned.\n\n- We **always** pack light.\n- The van is booked a week ahead.\n';
const JOURNAL =
  '# How the runs go\n\nWhat Pilot is watching.\n\n- Reviews take **two** rounds: slices 12 and 14.\n- The suite ran red once.\n\n## 19 November, slice 14, the run\n\nThe run took 1h 40m.\n';
/**
 * The project's own documents a save shows live in: what each is called, its title before its first
 * save, the project's name where none is given, and words of the text saved.
 */
const SAVED = [
  { role: 'handbook', named: 'handbook', born: 'Handbook', shows: 'How the trip is planned.' },
  { role: 'journal', named: 'journal', born: 'Journal', shows: 'What Pilot is watching.' },
  { role: 'draft', named: 'project document', born: null, shows: 'How the trip is planned.' },
] as const;
const textOf = (role: (typeof SAVED)[number]['role'], name: string) =>
  role === 'handbook' ? HANDBOOK : role === 'journal' ? JOURNAL : `# ${name}\n\nHow the trip is planned.\n`;
const NOTE = { id: 'one', summary: 'Summary one', content: 'Content one' };
const MAP: AttachedFile = { title: 'Camp map', filename: 'camp-map.md', content_type: 'text/markdown', content: '# The camp\n\nBy the lake.\n' };

/** The batch an attachment of the project came in, as its timeline reads it. */
async function batchOf(projects: Projects, projectId: string, attachmentId: string): Promise<number> {
  const { items } = await projects.timeline(projectId);
  return items.flatMap((item) => item.attachments).find((attachment) => attachment.id === attachmentId)!.batch;
}

test.describe('The handbook', () => {
  test('its row in the side panel’s Documents opens it at its address in its tab, as it was saved', { tag: ['@core', '@flow'] }, async ({
    page,
    people,
    projects,
    projectHead,
    timeline,
    overlay,
    docTabs,
    panel,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Handbook'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'notice', title: 'We leave on Friday', text: '# We leave on Friday\n' });
    await projects.saveProjectDocument(id, 'handbook', HANDBOOK);
    await projects.endTurn(id);
    await projectHead.open(id);

    await panel.documentsTab.click();
    await expect(panel.handbook.title).toHaveText('How we travel');
    await panel.handbook.root.click();
    await expect(page).toHaveURL(handbookAddress(id));
    await expect(timeline.item(trip).root).toBeAttached();
    await expect(overlay.head).toHaveText('How we travel');
    await expect(overlay.document.locator('li')).toHaveText(['We always pack light.', 'The van is booked a week ahead.']);

    await docTabs.tab('handbook').close.click();
    await expect(overlay.root).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(id));
  });

  test('a draft has none: no row in its Documents, and the handbook’s address reads “The document did not load”', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    projectHead,
    overlay,
    docTabs,
    panel,
  }) => {
    const me = await people.signIn();
    const draft = await projects.make({ name: makeUnique('Draft'), state: 'draft', members: [me.handle!], notes: [NOTE] });
    await projectHead.open(draft);
    await expect(projectHead.draft).toBeVisible();
    await panel.documentsTab.click();
    await expect(panel.headings).toHaveText(['Attachments']);
    await expect(panel.handbook.root).toHaveCount(0);

    await page.goto(handbookAddress(draft));
    await expect(overlay.failed).toHaveText('The document did not load.');
    await expect(overlay.title).toHaveCount(0);
    await expect(overlay.foot).toHaveCount(0);
    await docTabs.tab('handbook').close.click();
    await expect(page).toHaveURL(projectAddress(draft));
  });
});

test.describe('The project document', () => {
  test('reads a save that renames the project live, its title and the project’s name with it', { tag: '@live' }, async ({
    people,
    projects,
    projectHead,
    overlay,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Before'), members: [me.handle!] });
    await overlay.openProjectDocument(id, 'draft');
    await deploymentSse.ensureConnected();
    await expect(overlay.empty).toBeVisible();

    const renamed = makeUnique('After');
    await projects.saveProjectDocument(id, 'draft', `# ${renamed}\n\nThe new name says what it is.\n`);
    await expect(overlay.title).toHaveText(renamed);
    await expect(projectHead.name).toHaveText(renamed);
    await expect(overlay.document).toHaveText('The new name says what it is.');
  });

  test('reads “The document did not load” where its read fails: an address naming no project', { tag: '@wire' }, async ({ page, people, overlay }) => {
    await people.signIn();
    await page.goto(`/projects/${randomUUID()}/project-document`);
    await expect(overlay.failed).toHaveText('The document did not load.');
    await expect(overlay.title).toHaveCount(0);
  });
});

test.describe('Live', () => {
  for (const { role, named, born, shows } of SAVED) {
    test(`the ${named} open in the overlay shows a save as it lands, Pilot’s dots with it, gone when the turn ends`, { tag: '@live' }, async ({
      people,
      projects,
      overlay,
      deploymentSse,
    }) => {
      const me = await people.signIn();
      const name = makeUnique('Live');
      const id = await projects.makeWithSession({ name, members: [me.handle!] });
      await overlay.openProjectDocument(id, role);
      await deploymentSse.ensureConnected();
      await expect(overlay.title).toHaveText(born ?? name);
      await expect(overlay.empty).toHaveText('Empty');
      await expect(overlay.writing).toHaveCount(0);

      await projects.saveProjectDocument(id, role, textOf(role, name));
      await expect(overlay.document).toContainText(shows);
      await expect(overlay.empty).toHaveCount(0);
      await expect(overlay.writing).toBeVisible();

      await projects.endTurn(id);
      await expect(overlay.writing).toHaveCount(0);
      await expect(overlay.document).toContainText(shows);
    });
  }
});

test.describe('A stream that comes back up', () => {
  for (const { role, named, shows } of SAVED) {
    test(`reads again the ${named} open in the overlay, saved while the stream was down`, { tag: '@live' }, async ({
      people,
      projects,
      overlay,
      shell,
      outage,
      deploymentSse,
    }) => {
      const me = await people.signIn();
      const name = makeUnique('Down');
      const id = await projects.makeWithSession({ name, members: [me.handle!] });
      await overlay.openProjectDocument(id, role);
      await deploymentSse.ensureConnected();
      await expect(overlay.empty).toBeVisible();

      // The stream goes down and stays down, each attempt to open it again failing: the page says so
      // under its tint (F149).
      await outage.drop();
      await expect(shell.connection).toBeVisible();
      expect((await deploymentSse.getStatus()).isConnected).toBe(false);

      // The save's event reaches no one: the stream is down.
      await projects.saveProjectDocument(id, role, textOf(role, name));
      await outage.end();
      await deploymentSse.connect();
      await expect(overlay.document).toContainText(shows);
      await expect(overlay.empty).toHaveCount(0);
    });
  }
});

test.describe('A link to the project’s attached material', () => {
  test('in the project document opens the attachment where it hangs in a tab of its own, adding no entry, closing it showing the project document’s', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    overlay,
    docTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Linked'), members: [me.handle!] });
    const camp = await projects.place(id, { kind: 'notice', title: 'The camp', text: 'What we saw.\n' });
    const [map] = await projects.attach(camp, [MAP]);
    await projects.saveProjectDocument(id, 'draft', `# Linked\n\nThe camp is on [the map](attachments/${await batchOf(projects, id, map)}/camp-map.md).\n`);
    await projects.endTurn(id);
    await overlay.openProjectDocument(id, 'draft');

    const entries = await historyLength(page);
    await overlay.materialLinks.click();
    await expect(page).toHaveURL(await projects.linkAt(attachmentAddress(id, camp, map)));
    await expect(overlay.title).toHaveText('Camp map');
    await expect(overlay.sub).toHaveText('Attachment of “The camp”');
    await expect(overlay.attachment.prose).toContainText('By the lake.');
    expect(await docTabs.keys()).toEqual(['project-document', `attachment ${map}`]);
    expect(await historyLength(page)).toBe(entries);

    await docTabs.attachment(map).close.click();
    await expect(page).toHaveURL(projectDocumentAddress(id));
    await expect(docTabs.tab('project-document').show).toHaveAttribute('aria-selected', 'true');
    await expect(overlay.title).toHaveText('Linked');
  });
});

test.describe('On a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test('the handbook’s link to the project’s attached material opens the attachment as a view pushed over the handbook’s; Back shows the handbook where it was read, after the five minutes its read is kept unread too', { tag: '@cache' }, async ({
    page,
    people,
    projects,
    overlay,
    phoneTabs,
  }) => {
    await page.clock.install();
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Linked'), members: [me.handle!] });
    const camp = await projects.place(id, { kind: 'notice', title: 'The camp', text: 'What we saw.\n' });
    const [map] = await projects.attach(camp, [MAP]);
    const paragraphs = Array.from({ length: 60 }, (_, index) => `Paragraph ${index + 1} of the handbook.`).join('\n\n');
    const batch = await batchOf(projects, id, map);
    await projects.saveProjectDocument(id, 'handbook', `# How we travel\n\n${paragraphs}\n\nWe camp where [the map](attachments/${batch}/camp-map.md) says.\n`);
    await projects.endTurn(id);
    await overlay.openProjectDocument(id, 'handbook');
    await expect(overlay.document).toContainText('Paragraph 60 of the handbook.');
    await overlay.body.evaluate((body) => body.scrollTo({ top: body.scrollHeight }));
    await expect.poll(() => overlay.scrollTop()).toBeGreaterThan(0);
    const read = await overlay.scrollTop();

    await overlay.materialLinks.tap();
    await expect(page).toHaveURL(await projects.linkAt(attachmentAddress(id, camp, map)));
    await expect(overlay.title).toHaveText('Camp map');
    await expect(overlay.back).toBeVisible();
    expect(await overlay.scrollTop()).toBe(0);

    // Past the five minutes a query no one reads is kept for.
    await page.clock.fastForward('06:00');
    await overlay.back.tap();
    await expect(page).toHaveURL(handbookAddress(id));
    await expect(overlay.document).toContainText('Paragraph 60 of the handbook.');
    await expect.poll(() => overlay.scrollTop()).toBe(read);
    await overlay.back.tap();
    await expect(overlay.root).toHaveCount(0);
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
  });
});
