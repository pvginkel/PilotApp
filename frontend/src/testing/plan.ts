/** A plan's tasks and its open notes as a project's head gives them, invented, each named by its id. */

import type { ProjectHead } from '@/hooks/use-projects';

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
