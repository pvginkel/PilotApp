/**
 * A plan step's open notes (F3.6): the step is a button, its whole row, the sticky note at its end
 * in the primary while the notes show; a press shows them under its title and a second hides them,
 * and nothing of them shows on hover, which draws the row's tint and the pair alone. The pair and a
 * link act alone, and a drag over a note's words selects them. Each note stands behind a rule of
 * its own, a size down, its summary bold over its content (the mockup's `.plan-steps .step-note`).
 * On a phone the tint is a press's.
 * Several steps stand open at once, kept while the popover is closed, and on a phone while another
 * tab shows, until another project opens. The plan's popover is 400 px wide, its steps 5 px apart,
 * inside the window at every width off a phone, its head in one row or two (F3.8). What
 * else the popover and the Plan tab draw is the unit suite's, in src/components/shared/
 * steps-button.browser.test.tsx and src/components/projects/plan-popover.browser.test.tsx.
 */

import type { Locator, Page } from '@playwright/test';
import { cssColour } from '../../support/contrast';
import { test, expect } from '../../support/fixtures';
import { makeUnique } from '../../support/helpers';
import { note, step, boxOf } from './support';

const NO_TINT = 'rgba(0, 0, 0, 0)';
const TASKS = [
  step('a', 'done'),
  step('b', 'in_progress', [note('first'), note('second')]),
  step('c', 'pending', [note('third')]),
  step('d', 'pending'),
];
const summaries = (notes: Locator) => notes.getByTestId('project.plan.step.notes.note.summary');
const contents = (notes: Locator) => notes.getByTestId('project.plan.step.notes.note.content');
/** The mouse off the plan, on the top bar. */
const away = (page: Page) => page.mouse.move(1, 1);
/** The opacity of the pair a step's link icon stands in. */
const pairOpacity = (link: Locator) => link.evaluate((element) => getComputedStyle(element.closest('.pair')!).opacity);

test.describe('A step with open notes', () => {
  test('is a button, its whole row: a press shows its notes under its title, the sticky note in the primary, and a second hides them; several stand open at once, never a count', { tag: '@core' }, async ({
    page,
    people,
    projects,
    projectHead,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Notes'), members: [me.handle!], tasks: TASKS, notes: [note('plan')] });
    await projectHead.open(id);
    await projectHead.step.click();
    const [bare, noted, other] = ['Step a', 'Step b', 'Step c'].map((title) => projectHead.planStep(title));
    const [muted, primary] = [await cssColour(page, 'hsl(var(--muted-foreground))'), await cssColour(page, 'hsl(var(--primary))')];

    await expect(noted.notesButton).toHaveText('');
    await expect(noted.notesButton).toHaveAttribute('aria-expanded', 'false');
    await expect(noted.notesButton).toHaveCSS('color', muted);
    await expect(noted.notes).toHaveCount(0);
    // At the row's end, its padding aside.
    const [row, icon] = await Promise.all([noted.root, noted.notesButton].map(boxOf));
    expect(row.x + row.width - (icon.x + icon.width)).toBeCloseTo(14, 0);

    // On the title, on the mark, on the row's padding: the row is the button.
    await noted.root.getByTestId('project.plan.step.title').click();
    await expect(summaries(noted.notes)).toHaveText(['Summary first', 'Summary second']);
    await expect(contents(noted.notes)).toHaveText(['Content first', 'Content second']);
    await expect(noted.notesButton).toHaveAttribute('aria-expanded', 'true');
    await expect(noted.notesButton).toHaveCSS('color', primary);
    await noted.root.locator('.mark').click();
    await expect(noted.notes).toHaveCount(0);
    await expect(noted.notesButton).toHaveCSS('color', muted);
    await noted.root.click({ position: { x: 3, y: 3 } });
    await expect(noted.notes).toBeVisible();

    // Another step beside it, by its sticky note, and by the keyboard.
    await other.notesButton.click();
    await expect(summaries(other.notes)).toHaveText(['Summary third']);
    await expect(noted.notes).toBeVisible();
    await other.notesButton.press('Enter');
    await expect(other.notes).toHaveCount(0);
    await other.notesButton.press('Space');
    await expect(other.notes).toBeVisible();
    // A press on an open step's notes is the row's too.
    await contents(other.notes).click();
    await expect(other.notes).toHaveCount(0);
    await expect(noted.notes).toBeVisible();

    // A step without notes is no button.
    await expect(bare.notesButton).toHaveCount(0);
    await bare.root.click();
    await expect(bare.notes).toHaveCount(0);
    // The plan's own notes are the head's, not the popover's.
    await expect(projectHead.plan).not.toContainText('Summary plan');
  });

  test('shows nothing on hover but its row’s tint and the pair, a step without notes the pair alone', async ({ page, people, projects, projectHead }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Hover'), members: [me.handle!], tasks: TASKS });
    await projectHead.open(id);
    await projectHead.step.click();
    const [bare, noted] = ['Step a', 'Step b'].map((title) => projectHead.planStep(title));
    await away(page);
    const [plan, colour] = [await boxOf(projectHead.plan), await noted.notesButton.evaluate((element) => getComputedStyle(element).color)];
    await expect(noted.root).toHaveCSS('background-color', NO_TINT);
    expect(await pairOpacity(noted.link)).toBe('0');

    for (const place of [noted.root, noted.notesButton]) {
      await place.hover();
      await expect(noted.root).toHaveCSS('background-color', await cssColour(page, 'hsl(var(--muted))'));
      expect(await pairOpacity(noted.link)).toBe('1');
      await expect(noted.notes).toHaveCount(0);
      await expect(noted.notesButton).toHaveCSS('color', colour);
      expect(await boxOf(projectHead.plan)).toEqual(plan);
    }

    await bare.root.hover();
    await expect(bare.root).toHaveCSS('background-color', NO_TINT);
    expect(await pairOpacity(bare.link)).toBe('1');
    await expect(noted.root).toHaveCSS('background-color', NO_TINT);
  });

  test('lists each note under its title behind a rule of its own in the dividers’ colour, a size down, its summary bold over its content, muted, 8 px from the next', async ({
    page,
    people,
    projects,
    projectHead,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Look'), members: [me.handle!], tasks: TASKS });
    await projectHead.open(id);
    await projectHead.step.click();
    const noted = projectHead.planStep('Step b');
    await noted.root.click();
    const notes = noted.notes.getByTestId('project.plan.step.notes.note');
    await expect(notes).toHaveCount(2);

    const small = await projectHead.planHeading.evaluate((element) => getComputedStyle(element).fontSize);
    expect(parseFloat(small)).toBeLessThan(parseFloat(await noted.root.evaluate((element) => getComputedStyle(element).fontSize)));
    for (const index of [0, 1]) {
      await expect(notes.nth(index)).toHaveCSS('border-left', `2px solid ${await cssColour(page, 'hsl(var(--border))')}`);
      await expect(summaries(noted.notes).nth(index)).toHaveCSS('font-weight', '600');
      await expect(summaries(noted.notes).nth(index)).toHaveCSS('color', await cssColour(page, 'hsl(var(--foreground))'));
      await expect(contents(noted.notes).nth(index)).toHaveCSS('font-weight', '400');
      await expect(contents(noted.notes).nth(index)).toHaveCSS('color', await cssColour(page, 'hsl(var(--muted-foreground))'));
      for (const part of [summaries(noted.notes), contents(noted.notes)]) await expect(part.nth(index)).toHaveCSS('font-size', small);
    }
    const [title, first, second] = await Promise.all([noted.root.getByTestId('project.plan.step.title'), notes.nth(0), notes.nth(1)].map(boxOf));
    expect(first.x).toBeCloseTo(title.x, 1);
    expect(first.y - (title.y + title.height)).toBeCloseTo(6, 1);
    expect(second.y - (first.y + first.height)).toBeCloseTo(8, 1);
  });

  test('leaves the pair, a link in its title and a drag over a note’s words their own acts', async ({ page, backendUrl, people, projects, projectHead, chat, links }) => {
    await links.set({ ticket_url_template: `${backendUrl}/tickets/{id}` });
    const me = await people.signIn();
    const title = 'Port PL-7 to the lake';
    const id = await projects.makeWithSession({ name: makeUnique('Acts'), members: [me.handle!], tasks: [{ id: 'a', title, status: 'in_progress', notes: [note('one')] }] });
    await projectHead.open(id);
    await projectHead.step.click();
    const noted = projectHead.planStep(title);

    const opened = page.waitForEvent('popup');
    await noted.root.getByRole('link', { name: 'PL-7' }).click();
    await (await opened).close();
    await expect(noted.notes).toHaveCount(0);
    await noted.discuss.click();
    await expect(chat.chips).toHaveCount(1);
    await expect(noted.notes).toHaveCount(0);

    await noted.root.locator('.mark').click();
    await expect(noted.notes).toBeVisible();
    const words = await boxOf(contents(noted.notes));
    await page.mouse.move(words.x + 1, words.y + words.height / 2);
    await page.mouse.down();
    await page.mouse.move(words.x + 60, words.y + words.height / 2, { steps: 4 });
    await page.mouse.up();
    expect(await page.evaluate(() => getSelection()!.toString())).not.toBe('');
    await expect(noted.notes).toBeVisible();
    // The next press is the row's again.
    await noted.root.locator('.mark').click();
    await expect(noted.notes).toHaveCount(0);
  });

  test('left open stays open as the popover closes and another screen shows, until another project opens', async ({
    page,
    people,
    projects,
    projectHead,
    projectList,
    dashboard,
    shell,
  }) => {
    const me = await people.signIn();
    const [name, otherName] = [makeUnique('Kept'), makeUnique('Other')];
    const id = await projects.make({ name, members: [me.handle!], tasks: TASKS });
    // The other project has a step of the same id, and no plan is opened on it.
    await projects.make({ name: otherName, members: [me.handle!], tasks: TASKS });
    await projectHead.open(id);
    const [noted, other] = ['Step b', 'Step c'].map((title) => projectHead.planStep(title));
    await projectHead.step.click();
    await noted.root.click();
    await other.root.click();
    await expect(other.notes).toBeVisible();

    await page.keyboard.press('Escape');
    await expect(projectHead.plan).toHaveCount(0);
    await projectHead.step.click();
    for (const each of [noted, other]) await expect(each.notes).toBeVisible();
    await other.root.click();
    await page.keyboard.press('Escape');

    await shell.dashboardTab.click();
    await expect(dashboard.screen).toBeVisible();
    await shell.projectsTab.click();
    await expect(projectHead.name).toHaveText(name);
    await projectHead.step.click();
    await expect(noted.notes).toBeVisible();
    await expect(other.notes).toHaveCount(0);
    await page.keyboard.press('Escape');

    await projectList.tab(otherName).click();
    await expect(projectHead.name).toHaveText(otherName);
    await projectList.tab(name).click();
    await expect(projectHead.name).toHaveText(name);
    await projectHead.step.click();
    await expect(projectHead.planSteps).toHaveCount(4);
    await expect(noted.notes).toHaveCount(0);
  });
});

test.describe('The plan popover’s size', () => {
  test('is 400 px wide, its steps 5 px apart, inside the window at every width off a phone, its head in one row and in two', async ({ page, people, projects, projectHead }) => {
    const me = await people.signIn();
    // A short head keeps one row at every width; a long one takes two where it is tight.
    const short = await projects.make({ name: 'Go', members: [me.handle!], tasks: [step('d', 'pending')] });
    const long = await projects.make({
      name: `${makeUnique('Tight')} has a long name that runs on past its row`,
      ticket: 'PL-7',
      members: [me.handle!, 'ada'],
      tasks: TASKS,
    });
    const rows = new Set<string>();
    for (const id of [short, long]) {
      for (const width of [744, 800, 900, 1024, 1199, 1200, 1280, 1920]) {
        await page.setViewportSize({ width, height: 720 });
        await projectHead.open(id);
        await projectHead.step.click();
        const [plan, button] = await Promise.all([projectHead.plan, projectHead.step].map(boxOf));
        expect(plan.width, `at ${width}`).toBe(400);
        // Under its button, the whole of it.
        expect(plan.x, `at ${width}`).toBeLessThanOrEqual(button.x + 0.5);
        expect(plan.x + plan.width, `at ${width}`).toBeGreaterThanOrEqual(button.x + button.width - 0.5);
        expect(plan.x, `at ${width}`).toBeGreaterThanOrEqual(0);
        expect(plan.x + plan.width, `at ${width}`).toBeLessThanOrEqual(width);
        rows.add(`${id === short ? 'short' : 'long'} ${await projectHead.root.evaluate((head) => (head.classList.contains('two-rows') ? 'two' : 'one'))}`);
      }
    }
    expect([...rows].sort()).toEqual(['long one', 'long two', 'short one']);
    for (const side of ['padding-top', 'padding-bottom']) await expect(projectHead.planSteps.first()).toHaveCSS(side, '5px');
  });
});

test.describe('On a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test('a step left open in the Plan tab stays open as the tab is left, until another project opens', async ({
    people,
    projects,
    projectHead,
    projectList,
    phoneTabs,
    shell,
    timeline,
  }) => {
    const me = await people.signIn();
    const [name, otherName] = [makeUnique('Kept'), makeUnique('Other')];
    const id = await projects.make({ name, members: [me.handle!], tasks: TASKS });
    await projects.make({ name: otherName, members: [me.handle!], tasks: TASKS });
    await timeline.open(id);
    const [noted, other] = ['Step b', 'Step c'].map((title) => phoneTabs.planStep(title));

    await phoneTabs.tab('plan').tap();
    await noted.root.tap();
    await other.root.tap();
    for (const each of [noted, other]) await expect(each.notes).toBeVisible();
    await phoneTabs.tab('timeline').tap();
    await expect(phoneTabs.plan.root).toHaveCount(0);
    await projectHead.donut.tap();
    for (const each of [noted, other]) await expect(each.notes).toBeVisible();

    // The home and back is the same project still.
    const open = async (project: string) => {
      await shell.homeButton.tap();
      await projectList.tabName(project).tap();
      await expect(projectHead.name).toHaveText(project);
    };
    await open(name);
    await phoneTabs.tab('plan').tap();
    await expect(noted.notes).toBeVisible();

    await open(otherName);
    await open(name);
    await phoneTabs.tab('plan').tap();
    await expect(phoneTabs.plan.steps).toHaveCount(4);
    await expect(noted.notes).toHaveCount(0);
  });
});

test.describe('Under a finger', () => {
  // A screen with no hover, as a phone's is.
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });

  test('a step with notes in the Plan tab takes the tint while it is pressed, one without none', async ({ page, people, projects, phoneTabs, timeline }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Pressed'), members: [me.handle!], tasks: TASKS });
    await timeline.open(id);
    await phoneTabs.tab('plan').tap();
    for (const [title, tint] of [['Step b', await cssColour(page, 'hsl(var(--muted))')], ['Step a', NO_TINT]] as const) {
      const { root } = phoneTabs.planStep(title);
      await root.locator('.mark').hover();
      await expect(root).toHaveCSS('background-color', NO_TINT);
      await page.mouse.down();
      await expect(root).toHaveCSS('background-color', tint);
      await page.mouse.up();
      await expect(root).toHaveCSS('background-color', NO_TINT);
    }
  });
});
