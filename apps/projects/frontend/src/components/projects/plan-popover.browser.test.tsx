/**
 * A project's plan as its head and a phone's Plan tab show it (F2.2, F3.1, F3.7): opened, the
 * popover and the tab alike, at the first step in progress, or with none the first not started, at
 * the middle, a step near an end of the list at that end; each task's row and each note with the link
 * icon and Discuss at the end of its title's first line, under the mouse, their room kept (F187.1,
 * F187.2); on a phone the plan a page between the head and the tabs, its rows a thumb's height, a
 * step in progress in the popover's look, a step's notes opened in place by a tap on its row and
 * closed by a second, and the head's donut, which shows it. The button of steps itself is
 * steps-button.browser.test.tsx's, a step's notes off a phone plan-steps.browser.test.tsx's.
 */

import { describe, expect, test, vi } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { PhoneTabs } from '@/components/projects/phone-project';
import { PlanDonut, PlanPage, StepButton } from '@/components/projects/plan-popover';
import { DiscussContext } from '@/hooks/use-discuss';
import type { ProjectHead } from '@/hooks/use-projects';
import { boxOf, scrolled, textsOf, underMiddle } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { own } from '@/testing/own';
import { inProgressLook, planNote, planTask, stepLook } from '@/testing/plan';
import { tap } from 'pilot-ui/testing/touch';

type Task = ProjectHead['tasks'][number];

/** Each test's own: the steps pressed open are kept by the project (use-open-steps.ts). */
const projectId = () => own('camping');

const Head = ({ tasks }: { tasks: Task[] }) => (
  <header className="feed-head">
    <div className="grow" />
    <StepButton projectId={projectId()} tasks={tasks} />
  </header>
);

/** A phone's project on its Plan tab: its head, the page, the tabs at the bottom. */
const Phone = ({ tasks }: { tasks: Task[] }) => (
  <div className="project-main" style={{ height: 'calc(100vh / var(--zoom))' }}>
    <header className="feed-head phone-head" data-testid="head" />
    <div className="phone-page" data-tab="plan">
      <PlanPage projectId={projectId()} tasks={tasks} />
    </div>
    <PhoneTabs draft={false} tab="plan" count={0} unread={false} onTab={() => undefined} keyboardUp={false} />
  </div>
);

const onPhone = () => page.viewport(390, 844);
const middleOf = (locator: Locator) => {
  const { left, top, width, height } = boxOf(locator);
  return { x: left + width / 2, y: top + height / 2 };
};
/** The opacity of the pair a button of it stands in. */
const opacity = (button: Locator) => getComputedStyle(button.element().closest('.pair')!).opacity;

/** The pair's two buttons touch, the link icon left of Discuss, level. */
function touching(link: Locator, discuss: Locator) {
  const [a, b] = [boxOf(link), boxOf(discuss)];
  expect(Math.abs(a.right - b.left)).toBeLessThan(1);
  expect(a.top).toBeCloseTo(b.top, 0);
}

const code = (index: number) => String(index + 1).padStart(2, '0');
/** Sixty steps: those before `done` done, those of `going` in progress. */
const sixty = (done: number, going: number[]) =>
  Array.from({ length: 60 }, (_, index) => planTask(code(index), going.includes(index) ? 'in_progress' : index < done ? 'done' : 'pending'));

describe('The plan opens', () => {
  const shows = {
    'its popover': async (tasks: Task[]) => {
      const screen = await mount(<Head tasks={tasks} />);
      await screen.getByTestId('project.step').click();
      return { body: screen.getByTestId('project.plan.body'), rows: screen.getByTestId('project.plan.step') };
    },
    'a phone’s Plan tab': async (tasks: Task[]) => {
      await onPhone();
      const screen = await mount(<Phone tasks={tasks} />);
      return { body: screen.getByTestId('project.plan-page'), rows: screen.getByTestId('project.plan.step') };
    },
  };
  for (const [where, show] of Object.entries(shows)) {
    for (const [title, done, going, middle] of [
      ['with the first of two steps in progress at its middle', 40, [30, 50], 30],
      ['with none in progress, its first not started at its middle', 25, [], 25],
    ] as const) {
      test(`${where}, ${title}`, async () => {
        const { body, rows } = await show(sixty(done, [...going]));
        await expect.element(rows).toHaveLength(60);
        const { top, furthest } = scrolled(body);
        expect(furthest).toBeGreaterThan(600);
        expect(top).toBeGreaterThan(0);
        expect(top).toBeLessThan(furthest);
        expect(Math.abs(underMiddle(body, rows.nth(middle)))).toBeLessThanOrEqual(1);
      });
    }

    for (const [title, done, going, end] of [
      ['a step near the list’s start', 1, [1], 'top'],
      ['a step near the list’s end', 58, [58], 'foot'],
      ['every step done', 60, [], 'top'],
    ] as const) {
      test(`${where}, ${title}: at its ${end}`, async () => {
        const { body, rows } = await show(sixty(done, [...going]));
        await expect.element(rows).toHaveLength(60);
        const { top, furthest } = scrolled(body);
        expect(Math.abs(top - (end === 'top' ? 0 : furthest))).toBeLessThanOrEqual(end === 'top' ? 0 : 1);
        if (going.length > 0) await expect.element(rows.nth(going[0]!)).toBeInViewport({ ratio: 1 });
      });
    }
  }
});

test('a task’s row and its note each have the link icon and Discuss at the end of the title’s first line, shown under the mouse, their room kept; Discuss puts the task’s or the note’s link into the chat', async () => {
  const discuss = vi.fn();
  const note = planNote('n1', { summary: 'Pegs' });
  const pitch = planTask('t1', 'done', { title: 'Pitch the tent by the lake before the storm comes in over the hills' });
  const cook = planTask('t2', 'in_progress', { title: 'Cook', notes: [note] });
  const screen = await mount(
    <DiscussContext value={discuss}>
      <Head tasks={[pitch, cook]} />
    </DiscussContext>,
  );
  await screen.getByTestId('project.step').click();
  const row = (index: number) => {
    const root = screen.getByTestId('project.plan.step').nth(index);
    return {
      root,
      title: root.getByTestId('project.plan.step.title'),
      link: root.getByTestId('project.plan.step.link'),
      discuss: root.getByTestId('project.plan.step.discuss'),
      notesButton: root.getByTestId('project.plan.step.notes-button'),
    };
  };
  const [first, second] = [row(0), row(1)];
  await screen.getByTestId('project.plan.heading').hover();
  for (const button of [first.link, first.discuss]) expect(opacity(button)).toBe('0');
  // The room is kept: the title wraps the same with the pair shown.
  const title = boxOf(first.title);
  await first.root.hover();
  for (const button of [first.link, first.discuss]) expect(opacity(button)).toBe('1');
  expect(boxOf(first.title)).toEqual(title);
  touching(first.link, first.discuss);
  const own = boxOf(first.discuss);
  expect(own.top + own.height / 2).toBeLessThan(title.top + title.height / 2);
  expect(own.right).toBeLessThanOrEqual(title.right + 1);
  await expect.element(first.link).toHaveAttribute('data-link', pitch.link);
  await first.discuss.click();
  expect(discuss.mock.calls).toEqual([[pitch.link]]);

  // A step's note: its own pair under the mouse, the step's hidden meanwhile.
  await second.notesButton.click();
  const pegs = screen.getByTestId('project.plan.step.notes.note');
  const pegsLink = pegs.getByTestId('project.plan.step.notes.note.link');
  const pegsDiscuss = pegs.getByTestId('project.plan.step.notes.note.discuss');
  await pegs.hover();
  expect(opacity(pegsLink)).toBe('1');
  expect(opacity(second.link)).toBe('0');
  touching(pegsLink, pegsDiscuss);
  await expect.element(pegsLink).toHaveAttribute('data-link', note.link);
  await pegsDiscuss.click();
  expect(discuss.mock.lastCall).toEqual([note.link]);
});

describe('On a phone', () => {
  test('the plan is the popover’s content as a page between the head and the tabs, its rows a thumb’s height, a step in progress in the popover’s look, a step’s notes opened by a tap on its row, closed by a second', async () => {
    await onPhone();
    const tasks = [
      planTask('a', 'done'),
      planTask('b', 'in_progress', { notes: [planNote('tapped')] }),
      planTask('c', 'in_progress'),
      planTask('d', 'pending'),
    ];
    const screen = await mount(<Phone tasks={tasks} />);
    await expect.element(screen.getByTestId('project.plan-page.heading')).toHaveTextContent('The plan · 1 of 4 done');
    const rows = screen.getByTestId('project.plan.step');
    expect(textsOf(rows.getByTestId('project.plan.step.title'))).toEqual(['Step a', 'Step b', 'Step c', 'Step d']);
    expect(rows.elements().map((element) => (element as HTMLElement).dataset.state)).toEqual(['done', 'now', 'now', 'pending']);
    for (const row of rows.elements()) expect(row.getBoundingClientRect().height).toBeGreaterThanOrEqual(40);

    // It fills the space between the head and the tabs, across the screen.
    const [own, head, tabs] = ['project.plan-page', 'head', 'project.tabs'].map((testId) => boxOf(screen.getByTestId(testId)));
    expect(own!.left).toBe(0);
    expect(own!.width).toBeCloseTo(390, 0);
    expect(own!.top).toBeCloseTo(head!.bottom, 0);
    expect(own!.bottom).toBeCloseTo(tabs!.top, 0);

    expect(stepLook(rows.nth(2))).toEqual(inProgressLook());
    const noted = rows.nth(1);
    const notes = screen.getByTestId('project.plan.step.notes');
    await tap(middleOf(noted));
    await expect.element(notes).toBeVisible();
    expect(textsOf(notes.getByTestId('project.plan.step.notes.note.summary'))).toEqual(['Summary tapped']);
    await tap(middleOf(noted));
    await expect.element(notes).not.toBeInTheDocument();
  });

  test('a plan with no steps says so', async () => {
    await onPhone();
    const screen = await mount(<Phone tasks={[]} />);
    await expect.element(screen.getByTestId('project.plan-page.heading')).toHaveTextContent('The plan');
    await expect.element(screen.getByTestId('project.plan.step')).not.toBeInTheDocument();
    await expect.element(screen.getByTestId('project.plan-page.none')).toHaveTextContent('No steps yet.');
  });

  test('a tap on the head’s donut shows the plan, each time', async () => {
    await onPhone();
    const show = vi.fn();
    const screen = await mount(<PlanDonut tasks={[planTask('a', 'in_progress')]} onShow={show} />);
    const donut = screen.getByTestId('project.donut');
    await expect.element(donut).toHaveAccessibleName('The plan: 0 of 1 steps done · in progress: Step a');
    await tap(middleOf(donut));
    await expect.poll(() => show.mock.calls.length).toBe(1);
    await tap(middleOf(donut));
    await expect.poll(() => show.mock.calls.length).toBe(2);
  });
});
