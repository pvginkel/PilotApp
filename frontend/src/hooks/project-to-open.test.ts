/** The project the bare address opens off a phone (F1.6, F133), by the list as read and the id the browser remembers. That the address moves on to it is tests/projects/project-list.spec.ts's. */

import { expect, test } from 'vitest';
import { projectToOpen, type ProjectTab } from '@/hooks/use-projects';

const project = (id: string, member: boolean): ProjectTab => ({
  id,
  address: id,
  name: id,
  ticket: null,
  state: 'open',
  status: 'idle',
  member,
  finished_at: null,
  badge: { count: 0, urgent: false, folded: 0 },
  progress: { done: 0, total: 0, in_progress: [] },
});

test('The bare address opens the list’s first, the person’s own before another’s, when the remembered project left the list', () => {
  const [other, first, leaving] = [project('other', false), project('first', true), project('leaving', true)];
  expect(projectToOpen([other, first, leaving], 'leaving')).toBe(leaving);
  expect(projectToOpen([other, first], 'leaving')).toBe(first);
});
