/**
 * A project's tight head (F2) on its page: as wide as the window leaves it beside the project list
 * and the side panel, in two rows where its parts run past it in one, a tab open or not, its menu
 * clear of the panel, its members unfolding as the window widens; what gives way, and in which order,
 * is src/components/projects/tight-head.browser.test.tsx's. On a phone one line (F2.8): no ticket and
 * no switch, auto pilot's warning triangle in the switch's place while it shows, the donut alone
 * (F3.7), a finished and an archived project's chips their icon alone, the unattended icon just before
 * the donut, a draft's before its members; its members' circles, its name giving way, a draft's parts
 * and its chip are src/components/projects/tight-phone-head.browser.test.tsx's.
 */

import type { Locator } from '@playwright/test';
import type { ProjectHeadPage } from '../../support/page-objects/project-head-page';
import { cssColour } from '../../support/contrast';
import { test, expect } from '../../support/fixtures';
import { makeUnique } from '../../support/helpers';
import { PHONE_ZOOM } from '../../support/screen';
import { note, UNATTENDED, step, boxOf } from './support';

test.describe('A tight head beside the side panel', () => {
  const LONG_STEP = { id: 'a', title: 'A step whose title runs on well past what the head has room for', status: 'in_progress' as const, notes: [] };

  /** Six people on the record, the spec's own person first: the members in the order they join. */
  async function six(people: { other(handle: string, name?: string): Promise<void> }, me: string): Promise<{ handles: string[]; names: string[] }> {
    const others = [1, 2, 3, 4].map((n) => ({ handle: makeUnique(`m${n}`, 6), name: `Member ${n}` }));
    for (const other of others) await people.other(other.handle, other.name);
    return {
      handles: [me, 'ada', ...others.map((other) => other.handle)],
      names: ['Test Person', 'Ada Example', ...others.map((other) => other.name)],
    };
  }

  /**
   * Every part of the head that shows, left to right in its row, each clear of the next and inside
   * the head; in one row the step's anchor is its button's width, no blank standing beside it; in
   * either the step's button no wider than 350 px.
   */
  async function clear(projectHead: ProjectHeadPage, panel: { root: Locator }): Promise<void> {
    const parts = await projectHead.root.evaluate((head) =>
      Array.from(head.querySelectorAll(':scope > .head-row > *, .members > *, .step-anchor > .btn'))
        .filter((part) => !part.classList.contains('step-anchor') && !part.classList.contains('members') && !part.classList.contains('grow'))
        .map((part) => part.getBoundingClientRect())
        .filter((box) => box.width > 0)
        .map((box) => ({ left: box.left, right: box.right, top: box.top, bottom: box.bottom })),
    );
    const head = (await projectHead.root.boundingBox())!;
    for (const [index, part] of parts.slice(1).entries()) {
      // A part below the one before it starts the second row.
      if (part.top >= parts[index].bottom) continue;
      // The avatars overlap by 2px on purpose.
      expect(part.left).toBeGreaterThanOrEqual(parts[index].right - 2.01);
    }
    for (const part of parts) expect(part.right).toBeLessThanOrEqual(head.x + head.width);
    expect(head.x + head.width).toBeLessThanOrEqual((await panel.root.boundingBox())!.x);
    const blank = await projectHead.root.evaluate((element) => {
      const anchor = element.querySelector('.step-anchor');
      if (element.classList.contains('two-rows') || anchor === null) return 0;
      return anchor.getBoundingClientRect().width - anchor.querySelector('.btn')!.getBoundingClientRect().width;
    });
    expect(blank).toBeCloseTo(0, 1);
    // The step's button keeps its 350 px cap (D172) in either row, its anchor filling the second.
    const step = await projectHead.root.evaluate((element) => element.querySelector('.step-anchor > .btn')?.getBoundingClientRect().width ?? 0);
    expect(step).toBeLessThanOrEqual(350.01);
  }

  /** Whether the head stands in its two rows: the step below the name's row. */
  async function twoRows(projectHead: ProjectHeadPage): Promise<boolean> {
    const [name, stepButton] = await Promise.all([projectHead.name, projectHead.step].map(async (locator) => (await locator.boundingBox())!));
    return stepButton.y >= name.y + name.height;
  }

  test('an archived head at 1490px stands in its two rows once its parts at their floors run past it in one, over the tab line as with no tab open, and in one again once brought back, its members unfolding as the window widens', async ({
    page,
    people,
    projects,
    projectHead,
    panel,
    docTabs,
  }) => {
    await page.setViewportSize({ width: 1490, height: 720 });
    const me = await people.signIn({ name: 'Test Person' });
    const { handles, names } = await six(people, me.handle!);
    const id = await projects.make({
      name: `${makeUnique('Archived')} has a long name`,
      archived: true,
      ticket: 'PILOT-1207',
      members: handles,
      tasks: [LONG_STEP],
      notes: [note('one')],
    });
    await projectHead.open(id);
    await expect(panel.root).toBeVisible();

    await clear(projectHead, panel);
    expect(await twoRows(projectHead)).toBe(true);

    await panel.documentsTab.click();
    await panel.handbook.root.click();
    await expect(docTabs.tab('handbook').root).toBeVisible();
    await clear(projectHead, panel);
    expect(await twoRows(projectHead)).toBe(true);
    const [head, line] = await Promise.all([projectHead.root, docTabs.root].map(boxOf));
    expect(line.y).toBeCloseTo(head.y + head.height, 0);

    await projectHead.choose('bring-back');
    await projectHead.confirm('bring-back');
    await expect(projectHead.archived).toHaveCount(0);
    expect(await twoRows(projectHead)).toBe(false);
    await expect(projectHead.membersMore).toBeVisible();
    await clear(projectHead, panel);

    await page.setViewportSize({ width: 1900, height: 720 });
    await expect(projectHead.membersMore).toHaveCount(0);
    expect(await projectHead.memberAvatars.evaluateAll((avatars) => avatars.map((avatar) => avatar.getAttribute('title')))).toEqual(names);
    await clear(projectHead, panel);
  });
});

test.describe('The head on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test('is one line: the arrow to the home, the name, the donut alone, the members, the notes’ button and the menu, with no ticket, repo, switch or step button', async ({
    people,
    projects,
    projectHead,
    shell,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({
      name: makeUnique('Line'),
      ticket: 'PL-7',
      repo: 'pvginkel/Example',
      members: [me.handle!, 'ada'],
      tasks: [step('a', 'done'), step('b', 'in_progress')],
      notes: [note('one')],
    });
    await projectHead.open(id);

    for (const absent of [projectHead.ticket, projectHead.repo, projectHead.autopilot, projectHead.step]) await expect(absent).toHaveCount(0);
    await expect(projectHead.donut).toHaveText('');
    await expect(projectHead.donut).toHaveAttribute('title', '1 of 2 steps done · in progress: Step b');
    await expect(projectHead.donut).toHaveAccessibleName('The plan: 1 of 2 steps done · in progress: Step b');
    await expect(projectHead.donut.getByTestId('project.step.ring')).toBeVisible();
    await expect(projectHead.memberAvatars).toHaveCount(2);
    await expect(projectHead.membersMore).toHaveCount(0);

    const head = await boxOf(projectHead.root);
    expect(head.height).toBeCloseTo(52 * PHONE_ZOOM, 1);
    const parts = [
      shell.homeButton,
      projectHead.name,
      projectHead.donut,
      projectHead.members,
      projectHead.notesButton,
      projectHead.menuButton,
    ];
    const boxes = await Promise.all(parts.map(boxOf));
    for (const [index, box] of boxes.entries()) {
      expect(box.y + box.height / 2, `part ${index}`).toBeCloseTo(head.y + head.height / 2, -1);
      if (index > 0) expect(box.x, `part ${index}`).toBeGreaterThanOrEqual(boxes[index - 1].x + boxes[index - 1].width - 0.5);
    }
    expect(boxes.at(-1)!.x + boxes.at(-1)!.width).toBeLessThanOrEqual(390);

    await projectHead.notesButton.tap();
    await expect(projectHead.notes.getByTestId('project.notes.list.note.summary')).toHaveText(['Summary one']);
    const notes = await boxOf(projectHead.notes);
    expect(notes.x).toBeGreaterThanOrEqual(0);
    expect(notes.x + notes.width).toBeLessThanOrEqual(390);
  });

  test('the warning triangle stands where the switch would, after the name and before the unattended icon and the donut, while work briefed under the other setting is held', async ({
    page,
    people,
    projects,
    projectHead,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({
      name: `A rather long project name that cannot fit ${makeUnique('Warned')}`,
      members: [me.handle!, 'ada', 'ben'],
      autopilot: true,
      paused: true,
      unattended: true,
      notes: [note('one')],
    });
    const work = await projects.startWork(project, { title: 'Surveying', brief: 'Survey it.', cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('held');
    await projects.transition(project, 'autopilot_off');
    await projectHead.open(project);

    await expect(projectHead.autopilotWarning).toBeVisible();
    await expect(projectHead.autopilot).toHaveCount(0);
    await expect(projectHead.autopilotWarning.locator('svg')).toHaveCSS('color', await cssColour(page, 'hsl(var(--warning-text))'));
    const head = await boxOf(projectHead.root);
    expect(head.height).toBeCloseTo(52 * PHONE_ZOOM, 1);
    const parts = [projectHead.name, projectHead.autopilotWarning, projectHead.unattended, projectHead.donut, projectHead.members, projectHead.notesButton, projectHead.menuButton];
    const boxes = await Promise.all(parts.map(boxOf));
    for (const [index, box] of boxes.entries()) {
      expect(box.y + box.height / 2, `part ${index}`).toBeCloseTo(head.y + head.height / 2, -1);
      if (index > 0) expect(box.x, `part ${index}`).toBeGreaterThanOrEqual(boxes[index - 1].x + boxes[index - 1].width - 0.5);
    }
    expect(boxes.at(-1)!.x + boxes.at(-1)!.width).toBeLessThanOrEqual(390);
  });

  test('the unattended icon stands between the name and the donut, a draft’s between its Draft chip and its members, level with the rest, its tooltip saying what it means', async ({
    page,
    people,
    projects,
    projectHead,
  }) => {
    const me = await people.signIn();
    const open = await projects.make({ name: makeUnique('Unattended'), unattended: true, members: [me.handle!, 'ada'], tasks: [step('a', 'in_progress')] });
    const draft = await projects.make({ name: makeUnique('Unattended draft'), state: 'draft', unattended: true, members: [me.handle!] });

    for (const [id, before, after] of [
      [open, projectHead.name, projectHead.donut],
      [draft, projectHead.draft, projectHead.members],
    ] as const) {
      await projectHead.open(id);
      await expect(projectHead.unattended).toHaveAttribute('title', UNATTENDED);
      await expect(projectHead.unattended).toHaveAccessibleName(UNATTENDED);
      await expect(projectHead.unattended).toHaveCSS('color', await cssColour(page, 'hsl(var(--primary))'));
      const head = await boxOf(projectHead.root);
      expect(head.height).toBeCloseTo(52 * PHONE_ZOOM, 1);
      const [left, icon, right, menu] = await Promise.all([before, projectHead.unattended, after, projectHead.menuButton].map(boxOf));
      expect(icon.x).toBeGreaterThanOrEqual(left.x + left.width);
      expect(right.x).toBeGreaterThanOrEqual(icon.x + icon.width);
      expect(icon.y + icon.height / 2).toBeCloseTo(head.y + head.height / 2, -1);
      expect(menu.x + menu.width).toBeLessThanOrEqual(390);
    }
  });

  test('a finished project shows the Finished chip before the donut, an archived one its chip after the name, each its icon alone, its word on the tooltip and to a screen reader', async ({
    people,
    projects,
    projectHead,
  }) => {
    const me = await people.signIn();
    const finished = await projects.make({ name: makeUnique('Done'), state: 'finished', members: [me.handle!], tasks: [step('a', 'done')] });
    const archived = await projects.make({ name: makeUnique('Archived'), archived: true, members: [me.handle!] });

    await projectHead.open(finished);
    await expect(projectHead.finished).toHaveText('Finished');
    await expect(projectHead.finished).toHaveAttribute('title', 'Finished');
    await expect(projectHead.finished.locator('svg')).toBeVisible();
    expect((await boxOf(projectHead.finished)).width).toBeLessThan(30);
    await expect(projectHead.autopilot).toHaveCount(0);
    const [chip, donut] = await Promise.all([projectHead.finished, projectHead.donut].map(boxOf));
    expect(donut.x).toBeGreaterThanOrEqual(chip.x + chip.width);

    await projectHead.open(archived);
    await expect(projectHead.archived).toHaveText('Archived');
    await expect(projectHead.archived).toHaveAttribute('title', 'Archived');
    await expect(projectHead.archived.locator('svg')).toBeVisible();
    expect((await boxOf(projectHead.archived)).width).toBeLessThan(30);
    await expect(projectHead.autopilot).toHaveCount(0);
    expect((await boxOf(projectHead.archived)).x).toBeGreaterThan((await boxOf(projectHead.name)).x);
  });
});
