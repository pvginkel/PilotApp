/**
 * A plan step's open notes (F3.6) on the record: a press on the step shows those the record has under
 * it, never the plan's own, a second hides them, and its Discuss quotes it into the chat. Several
 * steps stand open at once, kept while the popover is closed, and on a phone while another tab shows,
 * until another project opens. How the step and its notes are drawn and pressed is the unit suite's,
 * in src/components/projects/plan-steps.browser.test.tsx and plan-steps.touch.test.tsx beside it, the
 * popover's size plan-popover-size.browser.test.tsx's, and what else the popover and the Plan tab draw
 * plan-popover.browser.test.tsx's and src/components/shared/steps-button.browser.test.tsx's.
 */

import { test, expect } from '../../support/fixtures';
import { makeUnique } from '../../support/helpers';
import { note, step } from './support';

const TASKS = [
  step('a', 'done'),
  step('b', 'in_progress', [note('first'), note('second')]),
  step('c', 'pending', [note('third')]),
  step('d', 'pending'),
];

test.describe('A step with open notes', () => {
  test('shows the notes the record has under it at a press on it, never the plan’s own, and a second press hides them; its Discuss quotes it into the chat', { tag: ['@core', '@wire'] }, async ({
    people,
    projects,
    projectHead,
    chat,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Notes'), members: [me.handle!], tasks: TASKS, notes: [note('plan')] });
    await projectHead.open(id);
    await projectHead.step.click();
    const { root, notes, discuss } = projectHead.planStep('Step b');
    await expect(notes).toHaveCount(0);

    await root.click();
    await expect(notes.getByTestId('project.plan.step.notes.note.summary')).toHaveText(['Summary first', 'Summary second']);
    await expect(notes.getByTestId('project.plan.step.notes.note.content')).toHaveText(['Content first', 'Content second']);
    await expect(projectHead.plan).not.toContainText('Summary plan');
    await root.click();
    await expect(notes).toHaveCount(0);
    await discuss.click();
    await expect(chat.chips).toHaveCount(1);
  });

  test('left open stays open as the popover closes and another screen shows, until another project opens', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    projectHead,
    projectList,
    dashboard,
    around,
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

    await around.dashboardEntry.click();
    await expect(dashboard.screen).toBeVisible();
    await around.projectsEntry.click();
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

test.describe('On a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test('a step left open in the Plan tab stays open as the tab is left, until another project opens', { tag: '@flow' }, async ({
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

