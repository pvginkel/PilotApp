/**
 * A document opened (F28) in its project: a document at its own address opens in its tab, in the
 * timeline's place under the tab line, the side panel beside it (F28.1, F97; the tab line whole in
 * src/components/projects/doc-tabs.browser.test.tsx), its title, its step and its segment bar in its
 * head (F28.2), its summary leading its prose and its blocks (F28.3). Its blocks take their answers
 * there, *Send answers* closing its tab, and a review's Reviewed leaving it open (F28.4). It stays live
 * and keeps its scroll, Pilot's dots and then *Edited <time>* with it (F28.7); a read that fails reads
 * "The document did not load" (F113). What it draws, and what each press in it does, are
 * src/components/overlay/document-overlay.browser.test.tsx's.
 */

import { randomUUID } from 'node:crypto';
import type { Locator } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { documentAddress } from '../support/page-objects/overlay-page';
import { projectAddress, type Projects } from '../support/projects';
import type { components } from '@/lib/api/generated/types';
import { setDesktopViewport } from '../support/screen';

type TimelineItem = components['schemas']['TimelineSchema.1fdd8ae.TimelineItemSchema'];

const ZONE = 'Europe/Amsterdam';
test.use({ timezoneId: ZONE });
const clock = (at: string) => new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: ZONE }).format(new Date(at));
const stamp = (at: string) =>
  new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short', timeZone: ZONE }).format(new Date(at));

const TENT = '```decision id=D1\noptions:\n  - Dome: up in five minutes\n  - Tunnel\nrecommend: Dome\n```\n';
const PITCH = '```question id=Q1\ndefault: Lake Garda\n```\n';
const VAN = '```action id=A1\n```\n';
const SUMMARY = 'Where we go, what we take and who drives.';
const TRIP = [
  `---\nsummary: ${SUMMARY}\n---\n`,
  'We leave on Friday.\n',
  '## Which tent?\n',
  TENT,
  '## Where do we pitch?\n',
  PITCH,
  '## Book the van\n',
  VAN,
  'We pack on Thursday.\n',
].join('\n');
const BUILD = [{ id: 'build', title: 'Build the card', status: 'in_progress' as const }];

/** The button's middle is the title's line's, which is not the head's. */
async function expectLevelWithTitle(button: Locator, title: Locator, head: Locator): Promise<void> {
  const middle = (box: { y: number; height: number }) => box.y + box.height / 2;
  const [at, line, whole] = [(await button.boundingBox())!, (await title.boundingBox())!, (await head.boundingBox())!];
  expect(Math.abs(middle(whole) - middle(line))).toBeGreaterThan(4);
  expect(Math.abs(middle(at) - middle(line))).toBeLessThanOrEqual(1);
}

/** An item as the project's timeline reads it. */
async function itemOf(projects: Projects, project: string, item: string): Promise<TimelineItem> {
  return (await projects.timeline(project)).items.find((each) => each.id === item)!;
}

test.describe('A document’s address', () => {
  test('opens it in its tab in its project’s timeline’s place: its title, step and segment bar in its head, the summary leading its body, then its prose and blocks', async ({
    page,
    people,
    projectList,
    projects,
    shell,
    timeline,
    overlay,
    docTabs,
    panel,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Overlay');
    const id = await projects.makeWithSession({ name, members: [me.handle!], tasks: BUILD });
    const text = TRIP.replace('---\n', '---\nstep: build\n');
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text });
    await overlay.open(id, trip);

    await expect(page).toHaveURL(await projects.linkAt(documentAddress(id, trip)));
    await expect(overlay.root).toBeVisible();
    await expect(timeline.item(trip).root).toBeAttached();
    await expect(projectList.tab(name)).toHaveAttribute('aria-current', 'page');

    await expect(overlay.title).toHaveText('The trip');
    await expect(overlay.step).toHaveText('Build the card');
    await expect(overlay.segments).toHaveCount(3);
    // The title bold, Discuss level with its line and not the middle of the head under it.
    expect(await overlay.title.evaluate((title) => getComputedStyle(title).fontWeight)).toBe('600');
    await expectLevelWithTitle(overlay.discuss, overlay.title, overlay.head);
    await expect(overlay.unsent).toHaveCount(0);
    await expect(overlay.doneChip).toHaveCount(0);
    await expect(overlay.edited).toHaveCount(0);

    await expect(overlay.summary).toHaveText(SUMMARY);
    expect(await overlay.body.locator('.column > *').evaluateAll((parts) => parts.map((part) => part.className))).toEqual([
      'lead',
      'sheet-doc',
    ]);
    expect(await overlay.document.locator('> *').evaluateAll((parts) => parts.map((part) => part.className))).toEqual([
      'prose',
      'prose',
      'block open',
      'prose',
      'block open',
      'prose',
      'block open',
      'prose',
    ]);
    await expect(overlay.blockAt('D1').kind).toHaveText('Decision');
    await expect(overlay.blockAt('Q1').answerField).toHaveAttribute('placeholder', 'Default: Lake Garda');
    await expect(overlay.blockAt('A1').done).toHaveText('Done');
    await expect(overlay.writing).toHaveCount(0);
    // The action has no recommendation: nothing sends until it is done.
    await expect(overlay.send).toHaveText('Send answers');
    await expect(overlay.send).toBeDisabled();

    // In the timeline's place under the tab line, left of the side panel, which stands open at the
    // window's right (F28.1, F98.1).
    const viewport = page.viewportSize()!;
    const box = (await overlay.root.boundingBox())!;
    const side = (await panel.root.boundingBox())!;
    const app = (await shell.app.boundingBox())!;
    const line = (await docTabs.root.boundingBox())!;
    expect(box.x + box.width).toBe(side.x);
    expect(side.x + side.width).toBe(viewport.width);
    expect(box.y).toBeCloseTo(line.y + line.height, 0);
    expect(box.y + box.height).toBe(app.y + app.height);
  });

  test('reads “The document did not load” for an address that names no document of the project', async ({
    page,
    people,
    projects,
    overlay,
    docTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Missing'), members: [me.handle!] });
    const other = await projects.makeWithSession({ name: makeUnique('Elsewhere'), members: [me.handle!] });
    const elsewhere = await projects.place(other, { kind: 'document', title: 'Elsewhere', text: TRIP });

    for (const address of [documentAddress(id, randomUUID()), documentAddress(id, elsewhere)]) {
      await page.goto(address);
      await expect(overlay.failed).toHaveText('The document did not load.');
      await expect(overlay.title).toHaveCount(0);
      await expect(overlay.foot).toHaveCount(0);
      await expect(docTabs.titles).toHaveText(['Document']);
      await docTabs.closeAll.click();
      await expect(page).toHaveURL(projectAddress(id));
    }
  });
});

test.describe('A document in its tab', () => {
  test('takes each answer in place, and Send answers sends them and closes its tab', { tag: '@core' }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Answer'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: TRIP });
    await overlay.open(id, trip);

    // One press that writes at a time (F148): each waits for the answer before it.
    await overlay.blockAt('A1').done.click();
    await expect(overlay.segment('A1')).toHaveClass(/\bdone\b/);
    await expect(overlay.unsent).toHaveText('Unsent');
    await overlay.blockAt('D1').option('Tunnel').click();
    await expect(overlay.segment('D1')).toHaveClass(/\bdone\b/);
    await expect(overlay.blockAt('D1').option('Tunnel')).toHaveAttribute('data-chosen', 'true');
    await overlay.blockAt('Q1').answerField.fill('The north shore');
    await overlay.blockAt('Q1').answerSend.click();
    await expect(overlay.segment('Q1')).toHaveClass(/\bdone\b/);

    await overlay.send.click();
    await expect(overlay.root).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(id));
    await expect(timeline.item(trip).root).toHaveAttribute('data-state', 'done');
    expect((await itemOf(projects, id, trip)).done).toMatchObject({ cause: 'marked', by: { kind: 'person', handle: me.handle } });
  });

  test('a review’s Reviewed in its foot marks it and leaves it open, Done', async ({ people, projects, overlay }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Review'), members: [me.handle!] });
    const review = await projects.place(id, { kind: 'review', title: 'The plan', text: 'Read the plan through.\n' });
    await overlay.open(id, review);

    await overlay.reviewed.click();
    await expect(overlay.doneChip).toHaveText('Done');
    const { done } = await itemOf(projects, id, review);
    await expect(overlay.done).toHaveText(`Done · ${stamp(done!.at)}`);
    await expect(overlay.root).toBeVisible();
  });

  test('stays live and keeps its scroll: Pilot’s save shows with its dots, and read again after the turn, Edited <time>', async ({
    page,
    people,
    projects,
    overlay,
    deploymentSse,
  }) => {
    await setDesktopViewport(page, { width: 1280, height: 520 });
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Live'), members: [me.handle!] });
    const paragraphs = Array.from({ length: 30 }, (_, index) => `Paragraph ${index + 1} of the trip.`).join('\n\n');
    const text = `---\ntitle: The long trip\n---\n\n${paragraphs}\n\n${TENT}\n${PITCH}`;
    const trip = await projects.place(id, { kind: 'document', title: 'The long trip', text });
    await overlay.open(id, trip);
    await deploymentSse.ensureConnected();
    await overlay.body.evaluate((body) => body.scrollTo({ top: 300 }));
    expect(await overlay.scrollTop()).toBe(300);

    await projects.save(trip, `${text}\nWe pack light.\n`);
    await expect(overlay.writing).toBeVisible();
    await expect(overlay.document).toContainText('We pack light.');
    expect(await overlay.scrollTop()).toBe(300);
    await expect(overlay.edited).toHaveCount(0);

    await projects.endTurn(id);
    await overlay.open(id, trip);
    await expect(overlay.writing).toHaveCount(0);
    const { edited_at: edited } = await itemOf(projects, id, trip);
    await expect(overlay.edited).toHaveText(`Edited ${clock(edited!)}`);
    await expect(overlay.edited.locator('.avatar')).toHaveAttribute('title', 'Pilot');
  });
});
