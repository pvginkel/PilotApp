/**
 * A work item's session log (F69), on its session's stream while it is open: its records as the chat
 * renders a reply, a run of calls, a sub-agent's card, the phantom fading in and gone at its record, under
 * what the server sent each turn, as Pilot's message; its tail the working cue while the session is held
 * or runs, else "Stopped by you · <time>" or "The turn ended · <time>" (F69.2). It stays at its end as its
 * records come in (src/hooks/use-sticky-bottom.browser.test.tsx has what lets go of it), follows the
 * item through a Resume, and Esc closes it. How it is drawn is src/components/overlay/'s: its head, a
 * start held or failed and an address that names no work item session-log-head.browser.test.tsx's, what
 * the server sent, cut and opened, session-log-sent.browser.test.tsx's, its cue's place
 * session-log-body.browser.test.tsx's. How its records make the turns, a wait in the background, an
 * effect of a call (F41) and a quote streaming in among them, is src/lib/chat/'s tests', what Thinking
 * counts from src/components/chat/reply.browser.test.tsx's, and the tail's words
 * src/lib/utils/status-labels.test.ts's.
 */

import { test, expect } from '../../support/fixtures';
import { rawTurn } from '../../support/controller';
import { projectAddress } from '../../support/projects';
import { ZONE, TITLE, clock, line, text, toolUse, toolResult, started } from './support';

test.use({ timezoneId: ZONE });

/** A text longer than the log's view. */
const LONG = Array.from({ length: 40 }, (_, index) => `${index + 1}. Rule ${index + 1}, by the margin.`).join('\n');

const blockStart = () =>
  line({ type: 'stream_event', event: { type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } }, parent_tool_use_id: null });
const delta = (words: string) =>
  line({ type: 'stream_event', event: { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: words } }, parent_tool_use_id: null });

test.describe('A work item’s session log', () => {
  test('opened from a running item shows its head, then streams its records as the chat renders a reply — the cue, a run of calls, a sub-agent’s card, the phantom — to the turn’s end', { tag: ['@core', '@live'] }, async ({
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment, name } = await projects.environment(project, work);
    await sessionLog.open(project, work);

    await expect(sessionLog.title).toHaveText('Session log');
    await expect(sessionLog.sub).toHaveText(`${TITLE}·${name}`);
    await expect(sessionLog.sentTexts).toHaveText('Survey the stylesheets.');
    // The server's lines while the session comes up show in the cue alone, its dots dancing.
    await expect(sessionLog.cue).toHaveText('Creating the session');
    await expect(sessionLog.dots).toBeVisible();
    await expect(sessionLog.tail).toHaveCount(0);

    // Consecutive calls are one line, its running call's words while one runs.
    await controller.play(environment, 'claude-1', [
      toolUse('toolu_read', 'Read', { file_path: '/work/Example/README.md' }),
      toolResult('toolu_read', '# Example'),
      toolUse('toolu_ls', 'Bash', { command: 'ls', description: 'List the files' }),
    ]);
    await expect(sessionLog.runs).toHaveText('List the files · 2 steps');
    await expect(sessionLog.cue).toHaveText('Working');
    await controller.play(environment, 'claude-1', [toolResult('toolu_ls', 'README.md')]);
    await expect(sessionLog.runs).toHaveText('Read a file, ran a command · 2 steps');

    // A sub-agent is a card under its call, done once it reported.
    await controller.play(environment, 'claude-1', rawTurn('turn_subagent'));
    await expect(sessionLog.agents).toHaveText('Survey the stylesheets · Explore agent');
    await expect(sessionLog.agents.getByLabel('Done')).toBeVisible();
    await expect(sessionLog.texts.last()).toHaveText('There are two stylesheets.');

    // The phantom streams the block under way, and its record replaces it.
    await controller.play(environment, 'claude-1', [blockStart(), delta('The readme is ')]);
    await expect(sessionLog.phantom).toHaveText('The readme is');
    await expect(sessionLog.cue).toHaveText('Writing');
    await controller.play(environment, 'claude-1', [delta('a two-line stub.'), text('final', 'The readme is a two-line stub.')]);
    await expect(sessionLog.phantom).toHaveCount(0);
    await expect(sessionLog.texts.last()).toHaveText('The readme is a two-line stub.');

    // A text longer than the view: the log stays at its end as it comes in.
    await controller.play(environment, 'claude-1', [text('long', LONG)]);
    await controller.finish(environment, 'claude-1');
    await expect.poll(async () => (await projects.item(project, work)).done?.cause).toBe('turn_ended');
    const { done } = await projects.item(project, work);
    await expect(sessionLog.tail).toHaveText(`The turn ended · ${clock(done!.at)}`);
    await expect(sessionLog.cue).toHaveCount(0);
    await expect(sessionLog.tail).toBeInViewport();
    await expect(sessionLog.sentTexts).not.toBeInViewport();
  });

  test('shows the message of a turn the gate holds before it is sent, a Resume made elsewhere while the project is paused: in a log open through it, and in one opened again onto the Turns it read before', { tag: '@cache' }, async ({
    people,
    projects,
    controller,
    timeline,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await timeline.open(project);
    const item = timeline.item(work);
    await item.work.sessionLog.click();
    await expect(sessionLog.sentTexts).toHaveText(['Survey the stylesheets.']);

    // A Resume no hook of this page made, of a turn that had a reply, held by the pause: its Turn
    // is stored and has no record.
    const lastKind = async () => (await projects.records(work)).records.at(-1)?.kind;
    const heldResume = async (reply: string) => {
      await controller.play(environment, 'claude-1', [text(reply, reply)]);
      await expect.poll(lastKind).toBe('claude');
      await projects.stop(work);
      await expect.poll(lastKind).toBe('result');
      await projects.transition(project, 'paused');
      await projects.resume(work);
      expect((await projects.work(project, work)).state).toBe('held');
    };
    await heldResume('Looking at the stylesheets.');
    await expect(sessionLog.cue).toHaveText('Paused');
    await expect(sessionLog.sentTexts).toHaveText(['Survey the stylesheets.', 'continue']);
    expect((await projects.records(work)).records.some((record) => record.turn === 2)).toBe(false);

    // Closed, the project resumed and the Turn sent, then another Resume held: the log opened
    // again reads its Turns again, though no record names the third and its state is the one it left.
    await sessionLog.close.click();
    await expect(sessionLog.overlay).toHaveCount(0);
    await projects.transition(project, 'resumed');
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
    await heldResume('There are two stylesheets.');
    await expect(item.work.cue).toHaveText('Paused');
    expect((await projects.records(work)).records.some((record) => record.turn === 3)).toBe(false);
    await item.work.sessionLog.click();
    await expect(sessionLog.cue).toHaveText('Paused');
    await expect(sessionLog.sentTexts).toHaveText(['Survey the stylesheets.', 'continue', 'continue']);
  });

  test('opened from a done item shows its records as they streamed and "The turn ended · <time>"; Esc closes it', { tag: '@persist' }, async ({
    page,
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await controller.play(environment, 'claude-1', rawTurn('turn_tool'));
    await controller.finish(environment, 'claude-1');
    await expect.poll(async () => (await projects.item(project, work)).done?.cause).toBe('turn_ended');
    const { done } = await projects.item(project, work);

    await sessionLog.open(project, work);
    await expect(sessionLog.tools).toHaveText(['Read …/Example/README.md']);
    await expect(sessionLog.texts).toHaveText(['The readme is a two-line stub.']);
    await expect(sessionLog.phantom).toHaveCount(0);
    await expect(sessionLog.cue).toHaveCount(0);
    await expect(sessionLog.tail).toHaveText(`The turn ended · ${clock(done!.at)}`);

    await page.keyboard.press('Escape');
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(project));
  });

  test('stopped by you reads "Stopped by you · <time>", and a Resume carries it on under the stopped turn', { tag: '@live' }, async ({
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await sessionLog.open(project, work);
    await controller.play(environment, 'claude-1', [text('looking', 'Looking at the stylesheets.')]);
    await expect(sessionLog.texts).toHaveText(['Looking at the stylesheets.']);

    const stopped = await projects.stop(work);
    await expect(sessionLog.tail).toHaveText(`Stopped by you · ${clock(stopped.stopped_at!)}`);
    await expect(sessionLog.tail).toHaveAttribute('data-mark', 'stopped');
    await expect(sessionLog.cue).toHaveCount(0);

    // Resume is refused until the interrupt's result has ended the stopped turn.
    await expect.poll(async () => (await projects.records(work)).records.at(-1)?.kind).toBe('result');
    await projects.resume(work);
    await expect(sessionLog.tail).toHaveCount(0);
    await expect(sessionLog.cue).toBeVisible();
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
    await controller.play(environment, 'claude-1', [text('two', 'There are two stylesheets.')]);
    await expect(sessionLog.turns).toHaveCount(2);
    await expect(sessionLog.turnEnds).toHaveText([/^\d\d:\d\d · Stopped$/]);
    await expect(sessionLog.texts).toHaveText(['Looking at the stylesheets.', 'There are two stylesheets.']);

    await controller.finish(environment, 'claude-1');
    await expect(sessionLog.tail).toHaveText(/^The turn ended · \d\d:\d\d$/);
  });
});
