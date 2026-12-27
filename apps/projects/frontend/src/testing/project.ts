/** A project's head as the API gives it, invented, each test's own fields over it. */

import type { ProjectHead } from '@/hooks/use-projects';
import { ADA, PROJECT_ID } from '@/testing/on-timeline';

/** Ada's open project Camping, with no plan, nothing open and nothing running. */
export const projectHead = (over: Partial<ProjectHead> = {}): ProjectHead => ({
  id: PROJECT_ID,
  address: 'camping',
  url: 'https://pilot.example.com/projects/camping',
  name: 'Camping',
  state: 'open',
  status: 'idle',
  archived: false,
  autopilot: false,
  autopilot_may_take: 0,
  create_refusal: null,
  creator: null,
  estimate: null,
  finished_with: null,
  member: true,
  members: [{ handle: ADA.handle, name: ADA.name, initials: ADA.initials, avatar_slot: 1 }],
  notes: [],
  open_items: 0,
  progress: { done: 0, in_progress: [], total: 0 },
  repo: null,
  running_work: [],
  stopped_work: [],
  tasks: [],
  ticket: null,
  unattended: false,
  ...over,
});

type RunningWork = ProjectHead['running_work'][number];

/** A work item that runs in the project, as its head names it. */
export const runningWork = (id: string, title: string): RunningWork => ({
  id,
  title,
  state: 'running',
  environment: 'example-1',
  eta: null,
  in_progress: [],
  pilots_own: false,
  seq: 1,
  steps_done: 0,
  steps_total: 0,
});
