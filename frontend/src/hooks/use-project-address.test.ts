/** The project an address names (D173), from what the page has read; the address itself opened is tests/projects/project-address.spec.ts's. */

import { expect, test } from 'vitest';
import { heldAt } from '@/hooks/use-project-address';
import type { components } from '@/lib/api/generated/types';

type ProjectList = components['schemas']['ProjectListResponseSchema.e86ccd6'];

const tab = (id: string, address: string): ProjectList['projects'][number] => ({
  id,
  address,
  name: null,
  state: 'open',
  status: null,
  finished_at: null,
  member: true,
  ticket: null,
  badge: { count: 0, folded: 0, urgent: false },
  progress: { done: 0, in_progress: [], total: 0 },
});

const DRAFT = '00000000-0000-4000-8000-000000000001';
const OPEN = '00000000-0000-4000-8000-000000000002';
const ARCHIVED = '00000000-0000-4000-8000-000000000003';
const LISTS: ProjectList[] = [{ projects: [tab(DRAFT, 'draft-3'), tab(OPEN, 'camping')] }, { projects: [tab(ARCHIVED, 'skiing')] }];

test.each([
  ['a draft’s name', 'draft-3', DRAFT],
  ['a slug', 'camping', OPEN],
  ['a slug of the archived ones', 'skiing', ARCHIVED],
  ['an id', OPEN, OPEN],
])('%s names its project by the project’s id', (_, address, id) => {
  expect(heldAt(address, LISTS)).toBe(id);
});

test('an id names its project with no list read, and an address no list holds waits for its lookup', () => {
  expect(heldAt(OPEN, [undefined, undefined])).toBe(OPEN);
  expect(heldAt('camping', [undefined, undefined])).toBeUndefined();
  expect(heldAt('sailing', LISTS)).toBeUndefined();
});
