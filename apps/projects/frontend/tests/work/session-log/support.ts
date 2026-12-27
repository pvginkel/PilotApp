/**
 * The helpers the session log's tests share.
 */

import { expect } from '../../support/fixtures';
import { makeUnique } from '../../support/helpers';
import type { People } from '../../support/people';
import type { Projects } from '../../support/projects';

export const ZONE = 'Europe/Amsterdam';

export const TITLE = 'Surveying the stylesheets';

/** A time of the API's as the page shows it. */
export const clock = (at: string) => new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: ZONE }).format(new Date(at));

// Invented lines in `claude`'s shapes (backend/tests/fixtures/raw/). Each names its conversation,
// as every line `claude` prints does, so that a Resume continues it.
const CONVERSATION = '3f6c2a8e-5b1d-4c7e-9a2f-8d4b6e1c0a57';
export const line = (value: object) => JSON.stringify({ ...value, session_id: CONVERSATION });
export const text = (id: string, words: string) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] }, parent_tool_use_id: null });
export const toolUse = (id: string, name: string, input: object) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'tool_use', id, name, input }] }, parent_tool_use_id: null });
export const toolResult = (id: string, content: string, isError = false) =>
  line({
    type: 'user',
    message: { role: 'user', content: [{ tool_use_id: id, type: 'tool_result', content, is_error: isError }] },
    parent_tool_use_id: null,
  });

interface Fixtures {
  people: People;
  projects: Projects;
}

/** A project, signed in as its member, and its work item's start. */
export async function started({ people, projects }: Fixtures, { paused = false, state = 'running' } = {}) {
  const me = await people.signIn();
  const project = await projects.make({ name: makeUnique('Log'), members: [me.handle!], paused });
  return { project, start: () => startIn(projects, project, state) };
}

/** A work item started in the project, once its session runs, or as far as its start goes. */
export async function startIn(projects: Projects, project: string, state: string): Promise<string> {
  const work = await projects.startWork(project, { title: TITLE, brief: 'Survey the stylesheets.', cwd: '/work/Example' });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe(state);
  return work;
}
