/** A plan's tasks and its open notes as a project's head gives them, invented, each named by its id; and how a step's row is drawn. */

import type { Locator } from 'vitest/browser';
import type { ProjectHead } from '@/hooks/use-projects';
import { cssColour } from 'pilot-ui/testing/colours';

type Task = ProjectHead['tasks'][number];
type Note = ProjectHead['notes'][number];

const PROJECT = 'https://pilot.example.com/projects/camping';

export const planNote = (id: string, over: Partial<Note> = {}): Note => ({
  id,
  summary: `Summary ${id}`,
  content: `Content ${id}`,
  link: `${PROJECT}/plan/notes/${id}`,
  ...over,
});

export const planTask = (id: string, status: Task['status'], over: Partial<Task> = {}): Task => ({
  id,
  title: `Step ${id}`,
  status,
  notes: [],
  link: `${PROJECT}/plan/tasks/${id}`,
  ...over,
});

/**
 * How a step's row is drawn, as the browser computes it: its title's colour and weight, its row's
 * background, its mark's border and fill, and the half that fills the mark of a step in progress,
 * none on another's.
 */
export function stepLook(row: Locator) {
  const [title, own, mark] = [row.css('.step-title'), row, row.css('.mark')].map((part) => getComputedStyle(part.element()));
  const half = getComputedStyle(row.css('.mark').element(), '::after');
  return {
    colour: title!.color,
    weight: title!.fontWeight,
    background: own!.backgroundColor,
    border: mark!.borderTopColor,
    fill: mark!.backgroundColor,
    half: half.content === 'none' ? null : half.backgroundColor,
  };
}

/** The one look of a step in progress (F3.8), wherever it is listed: its mark half-filled, its title in the text's colour, not bold, on no tint. */
export const inProgressLook = (): ReturnType<typeof stepLook> => ({
  colour: cssColour('hsl(var(--foreground))'),
  weight: '400',
  background: 'rgba(0, 0, 0, 0)',
  border: cssColour('hsl(var(--primary))'),
  fill: 'rgba(0, 0, 0, 0)',
  half: cssColour('hsl(var(--primary) / 0.45)'),
});
