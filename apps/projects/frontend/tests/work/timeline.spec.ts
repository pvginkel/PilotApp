/**
 * A work item on the timeline as its run goes on (F26), live as the server moves it (F80.2): its head's
 * env chip once its start has one, its pulse from its start and its running time once its run began
 * (F26.1, F12), and its one line (F26.2), the server's own words while the session comes up, the call it
 * runs alone, Thinking and Writing alone, the sub-agent it waits for and its description; and its
 * Session log, which opens the log (F26.3). How its head and its line are drawn, off a phone and on
 * one, is src/components/timeline/work-head.browser.test.tsx's, work-line-phases.browser.test.tsx's and
 * work-line.browser.test.tsx's, and every word the line has src/lib/utils/status-labels.test.ts's.
 * Done, it is a quieter line (F13.5, F26.6; src/components/timeline/item.browser.test.tsx), with the
 * Debrief where its session gave one (item-line-debrief.browser.test.tsx), which comes at its turn's end
 * in session-log/scroll-and-popover.spec.ts. A run of work items under its last member's dividers (F9.1)
 * is src/components/timeline/rows.test.ts's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { historyLength } from '../support/history';
import { slugOf } from '../support/projects';
import { sessionLogAddress } from '../support/page-objects/session-log-page';

const TITLE = 'Surveying the stylesheets';

// Invented lines in `claude`'s shapes (backend/tests/fixtures/raw/).
const line = (value: object) => JSON.stringify(value);
const toolUse = (id: string, name: string, input: object) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'tool_use', id, name, input }] }, parent_tool_use_id: null });
const toolResult = (id: string, content: string) =>
  line({ type: 'user', message: { role: 'user', content: [{ tool_use_id: id, type: 'tool_result', content }] }, parent_tool_use_id: null });
const blockStart = () =>
  line({ type: 'stream_event', event: { type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } }, parent_tool_use_id: null });

test.describe('An open work item', () => {
  test('comes up with the server’s words under its head’s pulse, then runs under its env chip and its running time, “0m”, its line the call it runs alone, Thinking and Writing alone, the agent it waits for and its description, live; its Session log opens the log, with no entry in the history', { tag: ['@core', '@live'] }, async ({
    people,
    projects,
    controller,
    timeline,
    sessionLog,
    page,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Work'), members: [me.handle!] });
    // The environment the start creates is held `provisioning`.
    await controller.settleCreates(null);
    await timeline.open(project);
    await deploymentSse.ensureConnected();

    const work = await projects.startWork(project, { title: TITLE, brief: 'Survey.', cwd: '/work/Example' });
    const item = timeline.item(work);
    await expect(item.kind).toHaveText('Work');
    await expect(item.title).toHaveText(TITLE);
    const { id: environment, name } = await projects.environment(project, work);
    expect(name).toBe(slugOf(project));
    await expect(item.work.environment).toHaveText(name);
    await expect(item.work.cue).toHaveText(`Preparing ${name}`);
    // The head's pulse from the start, the running time not yet.
    await expect(item.work.live.locator('.pulse')).toBeVisible();
    await expect(item.work.running).toHaveCount(0);

    await controller.setStatus(environment, 'running');
    await expect(item.work.running).toHaveText('0m');
    await expect(item.work.cue).toHaveText('Creating the session');
    await expect(item.work.detail).toHaveCount(0);

    await controller.play(environment, 'claude-1', [toolUse('toolu_read', 'Read', { file_path: '/work/Example/README.md' })]);
    await expect(item.work.line).toHaveText('Reading …/Example/README.md');
    // Thinking alone, never the call that finished before it.
    await controller.play(environment, 'claude-1', [toolResult('toolu_read', '# Example')]);
    await expect(item.work.line).toHaveText('Thinking');
    await controller.play(environment, 'claude-1', [blockStart()]);
    await expect(item.work.line).toHaveText('Writing');
    await controller.play(environment, 'claude-1', [
      toolUse('toolu_agent', 'Task', { subagent_type: 'Explore', description: 'Survey the stylesheets', prompt: 'Find them.' }),
    ]);
    await expect(item.work.cue).toHaveText('Waiting for the Explore agent');
    await expect(item.work.detail).toHaveText('Survey the stylesheets');
    await expect(item.work.live.locator('.pulse')).toBeVisible();

    // The session log keeps its dots while the turn runs.
    const entries = await historyLength(page);
    await item.work.sessionLog.click();
    await expect(page).toHaveURL(sessionLogAddress(project, work));
    await expect(sessionLog.item).toHaveText(TITLE);
    await expect(sessionLog.cue).toHaveText('Waiting for the Explore agent');
    await expect(sessionLog.dots).toBeVisible();
    expect(await historyLength(page)).toBe(entries);
  });
});
