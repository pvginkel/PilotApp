/**
 * A plan step's open notes in the plan's popover (F3.6): the step is a button, its whole row, the
 * sticky note at its end in the primary while the notes show; a press shows them under its title and
 * a second hides them, several steps open at once, and nothing of them shows on hover, which draws
 * the row's tint and the pair alone. The pair and a link act alone, and a drag over a note's words
 * selects them. Each note stands behind a rule of its own, a size down, its summary bold over its
 * content (the mockup's `.plan-steps .step-note`). The rest of the popover is
 * plan-popover.browser.test.tsx's, its own size plan-popover-size.browser.test.tsx's, the tint under a
 * finger plan-steps.touch.test.tsx's, and the steps kept open until another project opens
 * tests/projects/project-head/plan-steps.spec.ts's.
 */

import { describe, expect, test, vi } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import type { ProjectHead } from '@/hooks/use-projects';
import { linker } from '@/lib/links';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { mount } from '@/testing/mount';
import { newTabs } from '@/testing/new-tabs';
import { own } from '@/testing/own';
import { planNote, planTask } from '@/testing/plan';
import { projectHead } from '@/testing/project';
import { WholeProjectHead } from '@/testing/project-head';

const NO_TINT = 'rgba(0, 0, 0, 0)';
const TASKS = [
  planTask('a', 'done'),
  planTask('b', 'in_progress', { notes: [planNote('first'), planNote('second')] }),
  planTask('c', 'pending', { notes: [planNote('third')] }),
  planTask('d', 'pending'),
];

/** The head of a project of the test's own, whose steps pressed open are kept by the project (use-open-steps.ts), its plan open, by its parts. */
async function plan(over: Partial<ProjectHead>, { discuss, link }: { discuss?: (link: string) => void; link?: ReturnType<typeof linker> } = {}) {
  const screen = await mount(<WholeProjectHead project={projectHead({ id: own('camping'), ...over })} width={560} height={700} discuss={discuss} />, { link });
  await screen.getByTestId('project.step').click();
  const pop = screen.getByTestId('project.plan');
  await expect.element(pop).toBeVisible();
  return {
    pop,
    heading: pop.getByTestId('project.plan.heading'),
    step: (title: string) => {
      const root = pop.getByTestId('project.plan.step').filter({ has: page.getByText(title, { exact: true }) });
      const list = root.getByTestId('project.plan.step.notes');
      return {
        root,
        title: root.getByTestId('project.plan.step.title'),
        mark: root.css('.mark'),
        link: root.getByTestId('project.plan.step.link'),
        discuss: root.getByTestId('project.plan.step.discuss'),
        notesButton: root.getByTestId('project.plan.step.notes-button'),
        /** Its notes as its press shows them, each by its parts. */
        list,
        notes: list.getByTestId('project.plan.step.notes.note'),
        summaries: list.getByTestId('project.plan.step.notes.note.summary'),
        contents: list.getByTestId('project.plan.step.notes.note.content'),
      };
    },
  };
}

const styleOf = (locator: Locator) => getComputedStyle(locator.element());
/** The opacity of the pair a step's link icon stands in. */
const pairOpacity = (link: Locator) => getComputedStyle(link.element().closest('.pair')!).opacity;

describe('A step with open notes', () => {
  test('is a button, its whole row: a press shows its notes under its title, the sticky note in the primary, and a second hides them; several stand open at once, never a count', async () => {
    const { pop, step } = await plan({ tasks: TASKS, notes: [planNote('plan')] });
    const [bare, noted, other] = ['Step a', 'Step b', 'Step c'].map(step);
    const [muted, primary] = ['hsl(var(--muted-foreground))', 'hsl(var(--primary))'].map(cssColour);

    expect(noted!.notesButton.element().textContent).toBe('');
    await expect.element(noted!.notesButton).toHaveAttribute('aria-expanded', 'false');
    expect(styleOf(noted!.notesButton).color).toBe(muted);
    expect(noted!.list.query()).toBeNull();
    // At the row's end, its padding aside.
    expect(boxOf(noted!.root).right - boxOf(noted!.notesButton).right).toBeCloseTo(14, 0);

    // On the title, on the mark, on the row's padding: the row is the button.
    await noted!.title.click();
    await expect.element(noted!.summaries).toHaveLength(2);
    expect(textsOf(noted!.summaries)).toEqual(['Summary first', 'Summary second']);
    expect(textsOf(noted!.contents)).toEqual(['Content first', 'Content second']);
    await expect.element(noted!.notesButton).toHaveAttribute('aria-expanded', 'true');
    expect(styleOf(noted!.notesButton).color).toBe(primary);
    await noted!.mark.click();
    await expect.element(noted!.list).not.toBeInTheDocument();
    expect(styleOf(noted!.notesButton).color).toBe(muted);
    await noted!.root.click({ position: { x: 3, y: 3 } });
    await expect.element(noted!.list).toBeVisible();

    // Another step beside it, by its sticky note, and by the keyboard.
    await other!.notesButton.click();
    await expect.element(other!.summaries).toHaveLength(1);
    expect(textsOf(other!.summaries)).toEqual(['Summary third']);
    await expect.element(noted!.list).toBeVisible();
    (other!.notesButton.element() as HTMLElement).focus();
    await userEvent.keyboard('{Enter}');
    await expect.element(other!.list).not.toBeInTheDocument();
    await userEvent.keyboard(' ');
    await expect.element(other!.list).toBeVisible();
    // A press on an open step's notes is the row's too.
    await other!.contents.click();
    await expect.element(other!.list).not.toBeInTheDocument();
    await expect.element(noted!.list).toBeVisible();

    // A step without notes is no button.
    expect(bare!.notesButton.query()).toBeNull();
    await bare!.root.click();
    expect(bare!.list.query()).toBeNull();
    // The plan's own notes are the head's, not the popover's.
    expect(pop.element().textContent).not.toContain('Summary plan');
  });

  test('shows nothing on hover but its row’s tint and the pair, a step without notes the pair alone', async () => {
    const { pop, step } = await plan({ tasks: TASKS });
    const [bare, noted] = ['Step a', 'Step b'].map(step);
    // The mouse off the plan.
    await userEvent.pointer({ coords: { x: 1, y: 700 } });
    const [own, colour] = [boxOf(pop), styleOf(noted!.notesButton).color];
    expect(styleOf(noted!.root).backgroundColor).toBe(NO_TINT);
    expect(pairOpacity(noted!.link)).toBe('0');

    for (const place of [noted!.root, noted!.notesButton]) {
      await place.hover();
      expect(styleOf(noted!.root).backgroundColor).toBe(cssColour('hsl(var(--muted))'));
      expect(pairOpacity(noted!.link)).toBe('1');
      expect(noted!.list.query()).toBeNull();
      expect(styleOf(noted!.notesButton).color).toBe(colour);
      expect(boxOf(pop)).toEqual(own);
    }

    await bare!.root.hover();
    expect(styleOf(bare!.root).backgroundColor).toBe(NO_TINT);
    expect(pairOpacity(bare!.link)).toBe('1');
    expect(styleOf(noted!.root).backgroundColor).toBe(NO_TINT);
  });

  test('lists each note under its title behind a rule of its own in the dividers’ colour, a size down, its summary bold over its content, muted, 8 px from the next', async () => {
    const { heading, step } = await plan({ tasks: TASKS });
    const { root, title, notes, summaries, contents } = step('Step b');
    await root.click();
    await expect.element(notes).toHaveLength(2);

    const small = styleOf(heading).fontSize;
    expect(parseFloat(small)).toBeLessThan(parseFloat(styleOf(root).fontSize));
    for (const index of [0, 1]) {
      const [note, summary, content] = [notes, summaries, contents].map((part) => styleOf(part.nth(index)));
      expect(note!.borderLeft).toBe(`2px solid ${cssColour('hsl(var(--border))')}`);
      expect([summary!.fontWeight, summary!.color, summary!.fontSize]).toEqual(['600', cssColour('hsl(var(--foreground))'), small]);
      expect([content!.fontWeight, content!.color, content!.fontSize]).toEqual(['400', cssColour('hsl(var(--muted-foreground))'), small]);
    }
    const [own, first, second] = [title, notes.nth(0), notes.nth(1)].map(boxOf);
    expect(first!.left).toBeCloseTo(own!.left, 1);
    expect(first!.top - own!.bottom).toBeCloseTo(6, 1);
    expect(second!.top - first!.bottom).toBeCloseTo(8, 1);
  });

  test('leaves the pair, a link in its title and a drag over a note’s words their own acts', async () => {
    const link = linker({ ticket_id_pattern: '[A-Z]+-\\d+', ticket_url_template: 'https://tracker.example.com/tickets/{id}', environment_link_base_url: null, environments: [] });
    const discuss = vi.fn();
    const task = planTask('a', 'in_progress', { title: 'Port PL-7 to the lake', notes: [planNote('one')] });
    const { pop } = await plan({ tasks: [task] }, { discuss, link });
    const root = pop.getByTestId('project.plan.step');
    const [list, content] = [root.css('.note-list'), root.getByTestId('project.plan.step.notes.note.content')];

    const opened = newTabs();
    await root.getByRole('link', { name: 'PL-7' }).click();
    expect(opened).toEqual(['https://tracker.example.com/tickets/PL-7']);
    expect(list.query()).toBeNull();
    await root.getByTestId('project.plan.step.discuss').click();
    expect(discuss.mock.calls).toEqual([[task.link]]);
    expect(list.query()).toBeNull();

    await root.css('.mark').click();
    await expect.element(list).toBeVisible();
    const words = boxOf(content);
    const y = words.top + words.height / 2;
    await userEvent.pointer([
      { coords: { x: words.left + 1, y }, keys: '[MouseLeft>]' },
      ...[15, 30, 45, 60].map((by) => ({ coords: { x: words.left + by, y } })),
      { keys: '[/MouseLeft]' },
    ]);
    expect(getSelection()!.toString()).not.toBe('');
    await expect.element(list).toBeVisible();
    // The next press is the row's again.
    await root.css('.mark').click();
    await expect.element(list).not.toBeInTheDocument();
  });
});
