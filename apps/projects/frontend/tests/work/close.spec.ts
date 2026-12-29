/**
 * A stopped work item closed for good (DB decision 78; slice 042's D1; DB 345): Close's act, Close for
 * good, closes it on the server, cancelled by the person, with no Undo and no reason, its session as
 * its stop left it; its line stands under the cancelled mark, the focus on its title, it waits on
 * nobody, so the badge loses it, and the server refuses a Resume of it. Pilot's `stop_work` with a
 * reason stops a running item and closes it in the same act, its line carrying the reason under its
 * title, live. How Close asks first, on a stopped and on a failed item, how the closed line looks and
 * that an archived project disables it are src/components/timeline/work-close.browser.test.tsx's and
 * work-stop.browser.test.tsx's; the Close on the done line of a run waiting on its documents
 * item-line-close.browser.test.tsx's there, and that it comes to the page and goes pause.spec.ts's.
 * That a closed run's documents are read is backend/tests/services/session_start/test_session_start_stops_close.py's
 * and turn_end_read_service/test_turn_end_read_service.py's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { People } from '../support/people';
import type { Projects } from '../support/projects';

const TITLE = 'Surveying the stylesheets';
const REASON = 'Replaced by the survey that takes the print sheets in';

/** An invented call in `claude`'s shape (backend/tests/fixtures/raw/), naming its conversation. */
const toolUse = (id: string, name: string, input: object) =>
  JSON.stringify({
    type: 'assistant',
    message: { id: `msg_${id}`, content: [{ type: 'tool_use', id, name, input }] },
    parent_tool_use_id: null,
    session_id: '2f6c8a13-5d7e-4b90-a1c4-6e8f0b2d4a57',
  });

interface Fixtures {
  people: People;
  projects: Projects;
}

/** A project, signed in as its member. */
async function setUp({ people, projects }: Fixtures) {
  const me = await people.signIn();
  const name = makeUnique('Close');
  const project = await projects.make({ name, members: [me.handle!] });
  return { me, name, project };
}

/** A work item started in the project, once it runs. */
async function startIn(projects: Projects, project: string): Promise<string> {
  const work = await projects.startWork(project, { title: TITLE, brief: 'Survey the stylesheets.', cwd: '/work/Example' });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
  return work;
}

/** A work item of the project that a person stopped, its stopped turn ended. */
async function stoppedIn(projects: Projects, project: string): Promise<string> {
  const work = await startIn(projects, project);
  await projects.stop(work);
  await expect.poll(async () => (await projects.records(work)).records.at(-1)?.kind).toBe('result');
  return work;
}

test.describe('Close', () => {
  test('confirmed, closes the item for good: its line under the cancelled mark, the focus on its title, the badge without it; the server refuses its Resume', { tag: ['@core', '@wire'] }, async ({
    people,
    projects,
    timeline,
    projectList,
    deploymentSse,
    backendUrl,
    page,
  }) => {
    const { me, name, project } = await setUp({ people, projects });
    const work = await stoppedIn(projects, project);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const tile = timeline.item(work);
    const item = tile.work;
    await expect(projectList.badge(name)).toHaveText('1');

    await item.close.click();
    await item.closeAsk.yes.click();

    await expect(tile.root).toHaveAttribute('data-state', 'done');
    await expect(tile.lineKind).toHaveClass('kind-icon cancelled');
    await expect(item.closeAsk.root).toHaveCount(0);
    await expect(tile.lineTitle).toHaveText(TITLE);
    await expect(tile.lineTitle).toBeFocused();
    await expect(projectList.badge(name)).toHaveCount(0);

    const closed = await projects.item(project, work);
    expect([closed.done?.cause, closed.done?.by?.handle, closed.done?.undo, closed.work?.state, closed.work?.note]).toEqual([
      'cancelled',
      me.handle,
      false,
      'stopped',
      null,
    ]);
    const resume = await page.request.post(`${backendUrl}/api/projects/ui/sessions/${work}/resume`);
    expect(resume.status()).toBe(409);
    expect(((await resume.json()) as { error: string }).error).toBe(`Cannot resume ${TITLE} because it is closed for good`);
  });
});

test.describe('A work item Pilot closed', () => {
  test('is stopped where it ran and closed in the same act, live: its line under the cancelled mark with Pilot’s reason under its title, the call’s line in the chat its effect', { tag: '@live' }, async ({
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Closed'), members: [me.handle!] });
    const work = await startIn(projects, project);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const tile = timeline.item(work);
    await expect(tile.work.running).toBeVisible();

    const { session } = await chats.start(project, 'The other survey takes the print sheets in; drop this one.');
    await controller.play(chats.store, session, [toolUse('toolu_stop', 'mcp__pilot__stop_work', { item: work, reason: REASON })]);
    await chats.stopWork(project, work, { reason: REASON, toolUseId: 'toolu_stop' });

    await expect(tile.root).toHaveAttribute('data-state', 'done');
    await expect(tile.lineKind).toHaveClass('kind-icon cancelled');
    await expect(tile.work.closeNote).toHaveText(REASON);
    await expect(tile.undo).toHaveCount(0);
    await expect(chat.root.getByTestId('chat.tool').last()).toHaveText(`Closed · ${TITLE}`);

    const closed = await projects.item(project, work);
    expect([closed.done?.cause, closed.done?.by?.kind, closed.done?.undo, closed.work?.state, closed.work?.note]).toEqual([
      'cancelled',
      'agent',
      false,
      'stopped',
      REASON,
    ]);
    expect(closed.work?.stopped_by?.kind).toBe('agent');

    await controller.finish(chats.store, session, 'success', 'Closed it.');
    await chats.idle(project);
  });
});
