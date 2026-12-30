/**
 * The plan's open notes in a project's head (F2.7, F57.2): a button while the plan has any of its
 * own, with no count, opening them, summary and content, nothing editable, its only buttons each
 * note's link icon and Discuss (F187.1), which puts the note into the chat; closed on Esc and on a
 * press outside. A step's notes are plan-popover.browser.test.tsx's.
 */

import { describe, expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { NotesButton } from '@/components/projects/plan-notes';
import { DiscussContext } from '@/hooks/use-discuss';
import type { ProjectHead } from '@/hooks/use-projects';
import { textsOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { planNote } from '@/testing/plan';
import { ShellKeys } from '@/testing/shell-keys';

const PROJECT_ID = '00000000-0000-4000-8000-0000000000a2';

const mounted = async (notes: ProjectHead['notes'], discuss = vi.fn()) => {
  const screen = await mount(
    <DiscussContext value={discuss}>
      <ShellKeys />
      <header className="feed-head">
        <h1>Camping</h1>
        <div className="grow" />
        <NotesButton projectId={PROJECT_ID} notes={notes} />
      </header>
    </DiscussContext>,
  );
  return { screen, button: screen.getByTestId('project.notes.button'), pop: screen.getByTestId('project.notes') };
};

describe('The plan’s notes', () => {
  test('a button in the head while the plan has open notes, opening them, summary and content, nothing editable', async () => {
    const { screen, button, pop } = await mounted([planNote('one'), planNote('two')]);
    await expect.element(button).toBeVisible();
    expect(button.element().textContent).toBe('');

    await button.click();
    await expect.element(pop).toBeVisible();
    expect(textsOf(pop.getByTestId('project.notes.list.note.summary'))).toEqual(['Summary one', 'Summary two']);
    expect(textsOf(pop.getByTestId('project.notes.list.note.content'))).toEqual(['Content one', 'Content two']);
    await expect.element(pop.css('input, textarea, select, [contenteditable]')).not.toBeInTheDocument();
    // Its only buttons are each note's link icon and Discuss.
    const buttons = pop.getByRole('button');
    await expect.element(buttons).toHaveLength(4);
    for (const [index, name] of ['Copy the link', 'Discuss', 'Copy the link', 'Discuss'].entries()) {
      await expect.element(buttons.nth(index)).toHaveAccessibleName(name);
    }

    await userEvent.keyboard('{Escape}');
    await expect.element(pop).not.toBeInTheDocument();
    await button.click();
    await expect.element(pop).toBeVisible();
    await screen.getByRole('heading', { name: 'Camping' }).click();
    await expect.element(pop).not.toBeInTheDocument();
  });

  test('no button with none', async () => {
    const { button } = await mounted([]);
    await expect.element(button).not.toBeInTheDocument();
  });

  test('a note’s Discuss puts the note’s link into the chat, its link icon beside it carrying the same', async () => {
    const discuss = vi.fn();
    const weather = planNote('n2', { summary: 'Weather' });
    const { button, pop } = await mounted([weather], discuss);
    await button.click();
    await pop.getByTestId('project.notes.list.note').hover();
    await expect.element(pop.getByTestId('project.notes.list.note.link')).toHaveAttribute('data-link', weather.link);
    await pop.getByTestId('project.notes.list.note.discuss').click();
    expect(discuss.mock.calls).toEqual([[weather.link]]);
  });
});
