/**
 * A project's tight head (F2): beside the side panel giving way in one order, the repo, the name,
 * the step's name to its floor, then the members folding to a count, then standing in two rows, its
 * menu clear of the panel, a tab open or not; on a phone one line (F2.8): no ticket and no switch,
 * auto pilot's warning triangle in the switch's place while it shows, the donut alone showing the
 * Plan tab (F3.7), the members two circles at most, level, the name giving way, a draft's, a
 * finished and an archived project's, their chips their icon alone, the unattended icon just before
 * the donut, a draft's before its members.
 */

import type { Locator, Page } from '@playwright/test';
import type { ProjectHeadPage } from '../../support/page-objects/project-head-page';
import { cssColour } from '../../support/contrast';
import { test, expect } from '../../support/fixtures';
import { makeUnique } from '../../support/helpers';
import { PHONE_ZOOM } from '../../support/screen';
import { note, UNATTENDED, step, draftChipAgainstShared, boxOf } from './support';

test.describe('A tight head beside the side panel', () => {
  const LONG_STEP = { id: 'a', title: 'A step whose title runs on well past what the head has room for', status: 'in_progress' as const, notes: [] };
  // The step's name gives way down to this width (steps-button.tsx).
  const NAME_FLOOR = 28;
  // The project's name gives way in one row down to this width, where it is wider (project-head.tsx).
  const PROJECT_NAME_FLOOR = 250;
  const cut = (locator: Locator) => locator.evaluate((element) => element.scrollWidth > element.clientWidth);
  const width = async (locator: Locator) => (await locator.boundingBox())!.width;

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

  /** Letter-spacing stands in for a wider font, as Jenkins' is. */
  async function widen(page: Page): Promise<void> {
    await page.addInitScript(() =>
      document.addEventListener('DOMContentLoaded', () => {
        const style = document.createElement('style');
        style.textContent = 'body { letter-spacing: 0.12em; }';
        document.head.append(style);
      }),
    );
  }

  test('gives way in the repo first, then the name above its floor, the ticket and the step’s name whole', async ({ page, people, projects, projectHead, panel }) => {
    await page.setViewportSize({ width: 1500, height: 720 });
    const me = await people.signIn();
    const id = await projects.make({
      name: `${makeUnique('Tight')} has a long name that runs on past its row`,
      ticket: 'PL-7',
      repo: 'pvginkel/a-repository-whose-name-runs-on-and-on',
      members: [me.handle!, 'ada'],
      tasks: [{ id: 'a', title: 'Import', status: 'in_progress', notes: [] }],
    });
    await projectHead.open(id);
    await expect(panel.root).toBeVisible();

    expect(await twoRows(projectHead)).toBe(false);
    expect(await width(projectHead.repo)).toBe(0);
    expect(await cut(projectHead.name)).toBe(true);
    expect(await width(projectHead.name)).toBeGreaterThan(PROJECT_NAME_FLOOR + 1);
    expect(await cut(projectHead.ticket)).toBe(false);
    expect(await cut(projectHead.step.getByTestId('project.step.name'))).toBe(false);
    await clear(projectHead, panel);
  });

  test('then the step’s name once the name is at its floor, 250px, the members whole while the step’s name is above its own', async ({
    page,
    people,
    projects,
    projectHead,
    panel,
  }) => {
    await page.setViewportSize({ width: 1440, height: 720 });
    const me = await people.signIn();
    const id = await projects.make({
      name: `${makeUnique('Tight')} has a long name that runs on`,
      ticket: 'PL-7',
      members: [me.handle!, 'ada', 'ben'],
      tasks: [LONG_STEP],
    });
    await projectHead.open(id);
    await expect(panel.root).toBeVisible();

    expect(await twoRows(projectHead)).toBe(false);
    expect(await cut(projectHead.name)).toBe(true);
    expect(await width(projectHead.name)).toBeCloseTo(PROJECT_NAME_FLOOR, 1);
    const name = projectHead.step.getByTestId('project.step.name');
    expect(await cut(name)).toBe(true);
    expect(await width(name)).toBeGreaterThan(NAME_FLOOR);
    await expect(projectHead.memberAvatars).toHaveCount(3);
    await expect(projectHead.membersMore).toHaveCount(0);
    await clear(projectHead, panel);
  });

  test('a name narrower than the floor gives way not at all, the step’s name giving way beside it', async ({ page, people, projects, projectHead, panel }) => {
    await page.setViewportSize({ width: 1340, height: 720 });
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Short'), ticket: 'PL-7', members: [me.handle!, 'ada'], tasks: [LONG_STEP] });
    await projectHead.open(id);
    await expect(panel.root).toBeVisible();

    expect(await twoRows(projectHead)).toBe(false);
    expect(await width(projectHead.name)).toBeLessThan(PROJECT_NAME_FLOOR);
    expect(await cut(projectHead.name)).toBe(false);
    expect(await cut(projectHead.step.getByTestId('project.step.name'))).toBe(true);
    await clear(projectHead, panel);
  });

  test('a name pressed to its own width shows whole, a fraction of a pixel in that width included', async ({ page, people, projects, projectHead, panel }) => {
    // The name a quarter of a pixel past a whole width: its text sized to nothing, a box of that width before it.
    await page.addInitScript(() =>
      document.addEventListener('DOMContentLoaded', () => {
        const style = document.createElement('style');
        style.textContent =
          '[data-testid="project.name"] { font-size: 0; } [data-testid="project.name"]::before { content: ""; display: inline-block; width: 120.25px; height: 1px; }';
        document.head.append(style);
      }),
    );
    await page.setViewportSize({ width: 1340, height: 720 });
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Short'), ticket: 'PL-7', members: [me.handle!, 'ada'], tasks: [LONG_STEP] });
    await projectHead.open(id);
    await expect(panel.root).toBeVisible();

    expect(await twoRows(projectHead)).toBe(false);
    expect(await cut(projectHead.step.getByTestId('project.step.name'))).toBe(true);
    expect(await width(projectHead.name)).toBeGreaterThanOrEqual(120.25);
    await clear(projectHead, panel);
  });

  test('the step button stands no wider than 350px, its name cut and its tooltip naming the steps in progress whole', async ({
    page,
    people,
    projects,
    projectHead,
    panel,
  }) => {
    await page.setViewportSize({ width: 1800, height: 720 });
    const me = await people.signIn();
    const other = { id: 'b', title: 'Another step in progress whose title is long as well', status: 'in_progress' as const, notes: [] };
    const id = await projects.make({ name: makeUnique('Cap'), members: [me.handle!], tasks: [LONG_STEP, other, step('c', 'done')] });
    await projectHead.open(id);
    await expect(panel.root).toBeVisible();

    expect(await width(projectHead.step)).toBeCloseTo(350, 1);
    expect(await cut(projectHead.step.getByTestId('project.step.name'))).toBe(true);
    await expect(projectHead.step.getByTestId('project.step.name')).toHaveText(LONG_STEP.title);
    await expect(projectHead.step).toHaveAttribute('title', `1 of 3 steps done · in progress: ${LONG_STEP.title}; ${other.title}`);
    expect(await cut(projectHead.name)).toBe(false);
    await clear(projectHead, panel);
  });

  test('the name gives way only for what the step button takes at its cap, above its floor beside a step at 350px', async ({
    page,
    people,
    projects,
    projectHead,
    panel,
  }) => {
    await page.setViewportSize({ width: 1700, height: 720 });
    const me = await people.signIn();
    const id = await projects.make({
      name: `${makeUnique('Tight')} has a long name that runs on`,
      ticket: 'PL-7',
      members: [me.handle!, 'ada', 'ben'],
      tasks: [LONG_STEP],
    });
    await projectHead.open(id);
    await expect(panel.root).toBeVisible();

    expect(await twoRows(projectHead)).toBe(false);
    expect(await width(projectHead.step)).toBeCloseTo(350, 1);
    expect(await cut(projectHead.name)).toBe(true);
    expect(await width(projectHead.name)).toBeGreaterThan(PROJECT_NAME_FLOOR + 1);
    await clear(projectHead, panel);
  });

  test('in its two rows the name has its row’s room, below its floor only where the row holds no more', async ({ page, people, projects, projectHead, panel }) => {
    await page.setViewportSize({ width: 1200, height: 720 });
    const me = await people.signIn();
    const id = await projects.make({
      name: `${makeUnique('Rows')} has a name long enough to fill a project’s head on its own`,
      archived: true,
      ticket: 'PILOT-1207',
      members: [me.handle!, 'ada'],
      tasks: [LONG_STEP],
    });
    await projectHead.open(id);
    await expect(panel.root).toBeVisible();

    expect(await twoRows(projectHead)).toBe(true);
    const [name, archived, autopilot] = await Promise.all([projectHead.name, projectHead.archived, projectHead.autopilot].map(async (locator) => (await locator.boundingBox())!));
    expect(name.width).toBeLessThan(PROJECT_NAME_FLOOR);
    // The name, the chip, the ticket and the switch fill the row.
    expect(autopilot.x + autopilot.width).toBeCloseTo((await projectHead.root.boundingBox())!.x + (await projectHead.root.boundingBox())!.width - 24, 0);
    expect(archived.x).toBeCloseTo(name.x + name.width + 12, 0);
    await clear(projectHead, panel);
  });

  test('gives way in the name once the repo has, the chips, the members and the icons whole, the menu inside the head and clear of the panel', async ({
    people,
    projects,
    projectHead,
    panel,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({
      name: `${makeUnique('Tight')} has a name long enough to fill a project’s head on its own`,
      state: 'finished',
      archived: true,
      ticket: 'PL-7',
      repo: 'pvginkel/Example',
      members: [me.handle!, 'ada'],
      tasks: [LONG_STEP],
      notes: [note('one')],
    });
    await projectHead.open(id);
    await expect(panel.root).toBeVisible();

    expect(await cut(projectHead.name)).toBe(true);
    for (const whole of [projectHead.archived, projectHead.finished, projectHead.ticket, projectHead.members]) expect(await cut(whole)).toBe(false);
    expect(await projectHead.root.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
    await clear(projectHead, panel);
    await projectHead.menuButton.click();
    await expect(projectHead.menuItems).toHaveText(['Bring back']);
  });

  test('a click on the ticket’s last pixels opens the ticket and flips no auto pilot', async ({
    page,
    backendUrl,
    people,
    projects,
    projectHead,
    panel,
    links,
  }) => {
    // One row, the repo given way and the name cut above its floor.
    await page.setViewportSize({ width: 1500, height: 720 });
    await links.set({ ticket_url_template: `${backendUrl}/tickets/{id}` });
    const me = await people.signIn();
    const id = await projects.make({
      name: 'Port the recipe importer to the API',
      ticket: 'RB-12',
      repo: 'pvginkel/Recipes',
      members: [me.handle!, 'ada'],
      tasks: [{ id: 'a', title: 'Write the importer', status: 'in_progress', notes: [] }],
    });
    await projectHead.open(id);
    await expect(panel.root).toBeVisible();
    expect(await width(projectHead.repo)).toBe(0);

    const ticket = projectHead.ticket.getByRole('link', { name: 'RB-12' });
    const box = (await ticket.boundingBox())!;
    expect(box.x + box.width).toBeLessThanOrEqual((await projectHead.autopilot.boundingBox())!.x);
    const opened = page.waitForEvent('popup');
    await ticket.click({ position: { x: box.width - 0.5, y: box.height / 2 } });
    expect((await opened).url()).toBe(`${backendUrl}/tickets/RB-12`);
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'false');
    expect((await projects.head(id)).autopilot).toBe(false);
  });

  test('the step’s ring stays clear of the first member, and the ticket of the Finished chip', async ({ page, people, projects, projectHead, panel }) => {
    await page.setViewportSize({ width: 1200, height: 720 });
    const me = await people.signIn({ name: 'Test Person' });
    const { handles } = await six(people, me.handle!);
    const id = await projects.make({
      name: `${makeUnique('Ring')} has a long name`,
      state: 'finished',
      ticket: 'RB-12',
      members: handles,
      tasks: [LONG_STEP],
    });
    await projectHead.open(id);
    await expect(panel.root).toBeVisible();

    const [ring, avatar, ticket, finished] = await Promise.all(
      [projectHead.ring, projectHead.memberAvatars.first(), projectHead.ticket, projectHead.finished].map(async (locator) => (await locator.boundingBox())!),
    );
    expect(ring.x + ring.width).toBeLessThanOrEqual(avatar.x);
    expect(ticket.x + ticket.width).toBeLessThanOrEqual(finished.x);
    await clear(projectHead, panel);
  });

  for (const font of ['the default font', 'a wider font'] as const) {
    test(`at 1480px, in ${font}, the members fold last to the first avatars and a count naming the rest, the names at their floors and the menu inside the head`, async ({
      page,
      people,
      projects,
      projectHead,
      panel,
    }) => {
      await page.setViewportSize({ width: 1480, height: 720 });
      if (font === 'a wider font') await widen(page);
      const me = await people.signIn({ name: 'Test Person' });
      const { handles, names } = await six(people, me.handle!);
      const id = await projects.make({
        name: `${makeUnique('Six')} has a long name that runs on`,
        ticket: 'RB-1207',
        repo: 'pvginkel/Recipes',
        members: handles,
        tasks: [LONG_STEP],
        notes: [note('one')],
      });
      await projectHead.open(id);
      await expect(panel.root).toBeVisible();

      await expect(projectHead.membersMore).toBeVisible();
      const shown = await projectHead.memberAvatars.count();
      expect(shown).toBeGreaterThanOrEqual(1);
      expect(await projectHead.memberAvatars.evaluateAll((avatars) => avatars.map((avatar) => avatar.getAttribute('title')))).toEqual(names.slice(0, shown));
      await expect(projectHead.membersMore).toHaveText(`+${6 - shown}`);
      await expect(projectHead.membersMore).toHaveAttribute('title', names.slice(shown).join(', '));
      expect(await width(projectHead.step.getByTestId('project.step.name'))).toBeCloseTo(NAME_FLOOR, 0);
      expect(await width(projectHead.name)).toBeCloseTo(PROJECT_NAME_FLOOR, 1);
      expect(await twoRows(projectHead)).toBe(false);
      await clear(projectHead, panel);
    });
  }

  for (const font of ['the default font', 'a wider font'] as const) {
    test(`an archived head at 1490px, in ${font}, stands in its two rows once its parts at their floors run past it in one, and in one again once brought back`, async ({
      page,
      people,
      projects,
      projectHead,
      panel,
    }) => {
      await page.setViewportSize({ width: 1490, height: 720 });
      if (font === 'a wider font') await widen(page);
      const me = await people.signIn({ name: 'Test Person' });
      const { handles } = await six(people, me.handle!);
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

      await projectHead.choose('bring-back');
      await projectHead.confirm('bring-back');
      await expect(projectHead.archived).toHaveCount(0);
      expect(await twoRows(projectHead)).toBe(false);
      await clear(projectHead, panel);
    });
  }

  test('an archived head at 1200px with a tab open stands in its two rows over the tab line, as with none', async ({
    page,
    people,
    projects,
    projectHead,
    panel,
    docTabs,
  }) => {
    await page.setViewportSize({ width: 1200, height: 720 });
    const me = await people.signIn({ name: 'Test Person' });
    const { handles } = await six(people, me.handle!);
    const id = await projects.make({
      name: `${makeUnique('Archived')} has a long name`,
      archived: true,
      ticket: 'PILOT-1207',
      members: handles,
      tasks: [LONG_STEP],
      notes: [note('one')],
    });
    await projectHead.open(id);
    expect(await twoRows(projectHead)).toBe(true);

    await panel.documentsTab.click();
    await panel.handbook.root.click();
    await expect(docTabs.tab('handbook').root).toBeVisible();
    await clear(projectHead, panel);
    expect(await twoRows(projectHead)).toBe(true);
    const [head, line] = await Promise.all([projectHead.root.boundingBox(), docTabs.root.boundingBox()]);
    expect(line!.y).toBeCloseTo(head!.y + head!.height, 0);
  });

  test('the members unfold as the window widens', async ({ page, people, projects, projectHead, panel }) => {
    await page.setViewportSize({ width: 1330, height: 720 });
    const me = await people.signIn({ name: 'Test Person' });
    const { handles } = await six(people, me.handle!);
    const id = await projects.make({ name: makeUnique('Widen'), ticket: 'RB-12', members: handles, tasks: [LONG_STEP], notes: [note('one')] });
    await projectHead.open(id);
    await expect(panel.root).toBeVisible();
    await expect(projectHead.membersMore).toBeVisible();

    await page.setViewportSize({ width: 1700, height: 720 });
    await expect(projectHead.memberAvatars).toHaveCount(6);
    await expect(projectHead.membersMore).toHaveCount(0);
    await clear(projectHead, panel);
  });

  test('a draft’s chip, its members and its menu stay inside the head', async ({ page, people, projects, projectHead, panel }) => {
    await page.setViewportSize({ width: 1200, height: 720 });
    const me = await people.signIn({ name: 'Test Person' });
    const { handles } = await six(people, me.handle!);
    const id = await projects.make({
      name: `${makeUnique('Draft')} has a name long enough to fill a project’s head on its own`,
      state: 'draft',
      members: handles,
    });
    await projectHead.open(id);
    await expect(panel.root).toBeVisible();

    expect(await cut(projectHead.name)).toBe(true);
    expect(await cut(projectHead.draft)).toBe(false);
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

  test('a tap on the donut shows the Plan tab', async ({ people, projects, projectHead, phoneTabs }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Donut'), members: [me.handle!], tasks: [step('a', 'in_progress')] });
    await projectHead.open(id);
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');

    await projectHead.donut.tap();
    await expect(phoneTabs.tab('plan')).toHaveAttribute('aria-selected', 'true');
    await expect(phoneTabs.plan.steps.getByTestId('project.plan.step.title')).toHaveText(['Step a']);
    await expect(projectHead.plan).toHaveCount(0);
    await projectHead.donut.tap();
    await expect(phoneTabs.tab('plan')).toHaveAttribute('aria-selected', 'true');
  });

  test('the members are two circles at most: the first member’s avatar, then the second’s, or a “+N” level with it, naming the rest on its tooltip and to a screen reader', async ({
    people,
    projects,
    projectHead,
  }) => {
    const me = await people.signIn({ name: 'Test Person' });
    const many = await projects.make({ name: makeUnique('Many'), members: [me.handle!, 'ada', 'ben'] });
    const two = await projects.make({ name: makeUnique('Two'), members: ['ada', 'ben'] });
    const one = await projects.make({ name: makeUnique('One'), members: [me.handle!] });

    await projectHead.open(many);
    await expect(projectHead.memberAvatars).toHaveText(['TP']);
    await expect(projectHead.membersMore).toHaveText('+2');
    await expect(projectHead.membersMore).toHaveAttribute('title', 'Ada Example, Ben Example');
    await expect(projectHead.membersMore).toHaveAccessibleName('2 more: Ada Example, Ben Example');
    const [first, more] = [await boxOf(projectHead.memberAvatars.first()), await boxOf(projectHead.membersMore)];
    expect(more.x).toBeCloseTo(first.x + first.width - 2 * PHONE_ZOOM, 1);
    expect(more.width).toBe(first.width);
    expect([more.y, more.height]).toEqual([first.y, first.height]);

    await projectHead.open(two);
    await expect(projectHead.memberAvatars).toHaveText(['AE', 'BE']);
    await expect(projectHead.membersMore).toHaveCount(0);

    await projectHead.open(one);
    await expect(projectHead.members.locator('.avatar')).toHaveText(['TP']);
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

  test('a tight head gives way in the name, cut to nothing, the arrow to the home and every other part keeping its size, the menu inside the head', async ({
    page,
    people,
    projects,
    projectHead,
    shell,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({
      name: `A rather long project name that cannot fit ${makeUnique('Tight')}`,
      ticket: 'PL-1234',
      members: [me.handle!, 'ada', 'ben'],
      tasks: [step('a', 'in_progress')],
      notes: [note('one')],
    });
    await projectHead.open(id);

    await expect(projectHead.menuButton).toBeVisible();
    const kept = [shell.homeButton, projectHead.donut, projectHead.members, projectHead.notesButton, projectHead.menuButton];
    const widths = async () => Promise.all(kept.map(async (locator) => (await boxOf(locator)).width));
    const whole = await widths();
    expect(whole[0]).toBeCloseTo(36 * PHONE_ZOOM, 1);
    expect(await projectHead.name.evaluate((name) => name.scrollWidth > name.clientWidth)).toBe(true);
    const wide = await boxOf(projectHead.name);

    // A window as wide as the rest of the head: the name gives it every pixel, down to nothing.
    const rest = Math.ceil(390 - wide.width);
    await page.setViewportSize({ width: rest, height: 844 });
    await expect.poll(async () => (await boxOf(projectHead.name)).width).toBeLessThan(1);
    expect(await widths()).toEqual(whole);
    const menu = await boxOf(projectHead.menuButton);
    expect(menu.x + menu.width).toBeLessThanOrEqual(rest);
    expect((await boxOf(projectHead.root)).height).toBeCloseTo(52 * PHONE_ZOOM, 1);
  });

  test('its Draft chip’s word stands a pixel higher in its pill than a shared chip’s, the pill as high', async ({ people, projects, projectHead, timeline }) => {
    await draftChipAgainstShared(people, projects, projectHead, timeline);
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

  test('a draft’s is its arrow to the home, its name and Draft chip, its members and its menu', async ({ people, projects, projectHead, shell }) => {
    const me = await people.signIn();
    const name = makeUnique('Draft');
    const id = await projects.make({ name, state: 'draft', members: [me.handle!] });
    await projectHead.open(id);

    await expect(projectHead.name).toHaveText(name);
    await expect(projectHead.draft).toHaveText('Draft');
    for (const absent of [projectHead.autopilot, projectHead.donut, projectHead.notesButton]) await expect(absent).toHaveCount(0);
    const head = await boxOf(projectHead.root);
    const parts = await Promise.all([shell.homeButton, projectHead.name, projectHead.draft, projectHead.members, projectHead.menuButton].map(boxOf));
    for (const box of parts) expect(box.y + box.height / 2).toBeCloseTo(head.y + head.height / 2, -1);
    expect(parts[4].x + parts[4].width).toBeLessThanOrEqual(390);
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

  test('an archived and a finished head with three members and the notes’ button hold one line, the menu inside the head, the unattended icon among them or not', async ({
    people,
    projects,
    projectHead,
  }) => {
    const me = await people.signIn();
    const parts = { members: [me.handle!, 'ada', 'ben'], tasks: [step('a', 'done')], notes: [note('one')] };
    const ids: string[] = [];
    for (const unattended of [false, true]) {
      ids.push(await projects.make({ name: makeUnique('Shelved'), archived: true, unattended, ...parts }));
      ids.push(await projects.make({ name: makeUnique('Ended'), state: 'finished', unattended, ...parts }));
    }

    for (const id of ids) {
      await projectHead.open(id);
      await expect(projectHead.menuButton).toBeVisible();
      await expect(projectHead.notesButton).toBeVisible();
      const head = await boxOf(projectHead.root);
      expect(head.height).toBeCloseTo(52 * PHONE_ZOOM, 1);
      const menu = await boxOf(projectHead.menuButton);
      expect(menu.x + menu.width).toBeLessThanOrEqual(390);
      expect(menu.y + menu.height / 2).toBeCloseTo(head.y + head.height / 2, -1);
    }
  });
});
