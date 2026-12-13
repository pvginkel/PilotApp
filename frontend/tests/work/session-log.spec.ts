/**
 * A work item's session log (F69): at its own address, off a phone a popover over the tab showing,
 * in one place and of one size, closed by its cross, Esc, a press outside it or its own button,
 * with no Discuss (F69.1); its head "Session log", the session's id its tooltip, over the item's
 * title and its environment in a work item's env chip, going nowhere, once its start has one, a
 * dot between them alone; its
 * body the session's records as the chat renders a reply — a run of calls, a sub-agent's card,
 * the phantom fading in and gone at its record, a quote a chip once its tag has closed, each effect
 * of a call as its line where the call ran (F41) — streamed while it is open; its tail the working
 * cue while the session is held, starts or runs, its dots dancing while a turn runs or comes up and
 * Thinking counted from its turn's first record (W2, C2), else "Stopped by you · <time>", the environment
 * stopped under it or in error, "The turn ended · <time>" or "Failed · <time>" under the error
 * (F69.2, F125). Before each turn's reply stands what the server sent it, as Pilot's message,
 * cut after its first lines until Show more, Show less once opened (T5): the brief, a Resume's.
 * It follows the item through a Resume, sticks to its end until the reader scrolls up, and Esc
 * closes it. A done work item's Debrief opens its debrief where the log opens, off a phone in the
 * popover's place and of its frame, the log's own head carrying no Debrief there (F26.9).
 */

import { randomUUID } from 'node:crypto';
import { test, expect } from '../support/fixtures';
import { cssColour } from '../support/contrast';
import { modelTurns, rawTurn } from '../support/controller';
import { makeUnique } from '../support/helpers';
import { iconOf } from '../support/lines';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';
import { debriefAddress } from '../support/page-objects/debrief-page';
import { documentAddress } from '../support/page-objects/overlay-page';
import { sessionLogAddress } from '../support/page-objects/session-log-page';
import { attachmentAddress } from '../support/page-objects/timeline-page';
import { DrawnBar } from '../support/scroll-bar';

const ZONE = 'Europe/Amsterdam';
test.use({ timezoneId: ZONE });
const clock = (at: string) => new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: ZONE }).format(new Date(at));

const TITLE = 'Surveying the stylesheets';
const KUBECODER = 'https://kubecoder.example';

// Invented lines in `claude`'s shapes (backend/tests/fixtures/raw/). Each names its conversation,
// as every line `claude` prints does, so that a Resume continues it.
const CONVERSATION = '3f6c2a8e-5b1d-4c7e-9a2f-8d4b6e1c0a57';
const line = (value: object) => JSON.stringify({ ...value, session_id: CONVERSATION });
const text = (id: string, words: string) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] }, parent_tool_use_id: null });
const toolUse = (id: string, name: string, input: object) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'tool_use', id, name, input }] }, parent_tool_use_id: null });
const toolResult = (id: string, content: string, isError = false) =>
  line({
    type: 'user',
    message: { role: 'user', content: [{ tool_use_id: id, type: 'tool_result', content, is_error: isError }] },
    parent_tool_use_id: null,
  });
const blockStart = () =>
  line({ type: 'stream_event', event: { type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } }, parent_tool_use_id: null });
const delta = (words: string) =>
  line({ type: 'stream_event', event: { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: words } }, parent_tool_use_id: null });
const thinkingStart = () =>
  line({ type: 'stream_event', event: { type: 'content_block_start', index: 0, content_block: { type: 'thinking', thinking: '' } }, parent_tool_use_id: null });

// Files the session writes in its environment, registered and attached as its worker does.
const SURVEY_PATH = '/work/Example/survey.md';
const SURVEY = '# The survey\n\nNine of ten want the lake.\n';
const NOTES_PATH = '/work/Example/camp-notes.txt';
const ROUTE_PATH = '/work/Example/route.txt';

interface Fixtures {
  people: People;
  projects: Projects;
}

/** A project, signed in as its member, and its work item's start. */
async function started({ people, projects }: Fixtures, { paused = false, state = 'running' } = {}) {
  const me = await people.signIn();
  const project = await projects.make({ name: makeUnique('Log'), members: [me.handle!], paused });
  return { project, start: () => startIn(projects, project, state) };
}

/** A work item started in the project, once its session runs, or as far as its start goes. */
async function startIn(projects: Projects, project: string, state: string): Promise<string> {
  const work = await projects.startWork(project, { title: TITLE, brief: 'Survey the stylesheets.', cwd: '/work/Example' });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe(state);
  return work;
}


test.describe('A work item’s session log', () => {
  test('opened from a running item shows its head, then streams its records as the chat renders a reply — the cue, a run of calls, a sub-agent’s card, the phantom — to the turn’s end', async ({
    page,
    people,
    projects,
    controller,
    links,
    sessionLog,
  }) => {
    await links.set({ environment_link_base_url: KUBECODER });
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment, name } = await projects.environment(project, work);
    await sessionLog.open(project, work);

    await expect(sessionLog.title).toHaveText('Session log');
    await expect(sessionLog.title).toHaveAttribute('title', `Session ${work}`);
    await expect(sessionLog.item).toHaveText(TITLE);
    // A work item's env chip, its name and its tooltip, going nowhere though environments link (F93).
    await expect(sessionLog.environment).toHaveText(name);
    await expect(sessionLog.environment).toHaveAttribute('title', name);
    await expect(sessionLog.environment).toHaveClass(/\bchip\b.*\benv\b/);
    await expect(sessionLog.sub.locator('a, [role="link"]')).toHaveCount(0);
    await expect(sessionLog.environmentIcon).toBeHidden();
    await expect(sessionLog.sub).toHaveText(`${TITLE}·${name}`);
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
    // The cue's icon stands under the run's, each on the middle of its words' capitals.
    const [run, cue] = await Promise.all([iconOf(sessionLog.runs.getByRole('button')), iconOf(sessionLog.cue.getByTestId('chat.cue'))]);
    expect(Math.abs(run.off)).toBeLessThanOrEqual(0.5);
    expect(Math.abs(cue.off)).toBeLessThanOrEqual(0.5);
    expect(cue.left).toBe(run.left);
    expect(cue.inLine).toBe(run.inLine);
    await expect(sessionLog.tools).toHaveCount(0);
    await sessionLog.runs.getByRole('button').click();
    await expect(sessionLog.tools).toHaveText(['Read …/Example/README.md', 'List the files']);
    // Opened, the run stands in its box away from the mouse, a divider under its line, as in the chat.
    await page.mouse.move(0, 0);
    await expect(sessionLog.runs).toHaveAttribute('data-open', 'true');
    await expect(sessionLog.runs).not.toHaveCSS('border-top-color', 'rgba(0, 0, 0, 0)');
    await expect(sessionLog.runs.getByTestId('chat.run.steps')).toHaveCSS('border-top-width', '1px');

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

    await controller.finish(environment, 'claude-1');
    await expect.poll(async () => (await projects.item(project, work)).done?.cause).toBe('turn_ended');
    const { done } = await projects.item(project, work);
    await expect(sessionLog.tail).toHaveText(`The turn ended · ${clock(done!.at)}`);
    await expect(sessionLog.cue).toHaveCount(0);
  });

  test('counts Thinking from its turn’s first record, where no person sent the turn its message', async ({
    page,
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await page.clock.install();
    await sessionLog.open(project, work);
    await expect(sessionLog.cue).toHaveText('Creating the session');
    const [first] = (await projects.records(work)).records;

    // The page's clock stands still from here; the cue counts again once the page comes back into view.
    // eslint-disable-next-line no-restricted-properties -- The page's own clock, read to pause it.
    await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1_000));
    await controller.play(environment, 'claude-1', [thinkingStart()]);
    await expect(sessionLog.cue).toHaveText(/^Thinking · /);
    await page.clock.setSystemTime(Date.parse(first!.at) + 2 * 60_000);
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
    await expect(sessionLog.cue).toHaveText('Thinking · 2 min');
  });

  test('says in its tail what the run waits on, and for how long, once the model ended its turn on a command it left in the background, whose call reads as running until its notification; the worker’s nudge and the model’s answer to it leave both', async ({
    page,
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await page.clock.install();
    await sessionLog.open(project, work);
    await expect(sessionLog.cue).toHaveText('Creating the session');
    const [yielded, nudged, delivered] = modelTurns('turn_background');
    const WAITING = 'Waiting on a background command · Wait for the nightly import';
    const spinner = sessionLog.tools.locator('.animate-spin');

    // The page's clock stands still from here; the cue counts again once the page comes back into view.
    // eslint-disable-next-line no-restricted-properties -- The page's own clock, read to pause it.
    await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1_000));
    await controller.play(environment, 'claude-1', yielded!);
    await expect(sessionLog.texts).toHaveText(['The import is under way; I will carry on once it is done.']);
    await expect(sessionLog.cue).toHaveText(new RegExp(`^${WAITING} · `));
    await expect(sessionLog.cue.locator('svg')).toHaveClass(/\blucide-hourglass\b/);
    // The call has its result, that the command runs in the background, and reads as running.
    await expect(sessionLog.tools).toHaveText(['Wait for the nightly import']);
    await page.clock.runFor(1_000);
    await expect(spinner).toHaveCount(1);

    // The wait counts from the model's turn's end, through the worker's nudge and the model's WAITING.
    const { records } = await projects.records(work);
    const ended = records.find((record) => record.kind === 'claude' && (record.payload as { type?: string }).type === 'result')!;
    await controller.play(environment, 'claude-1', nudged!);
    await expect(sessionLog.texts).toHaveText(['The import is under way; I will carry on once it is done.', 'WAITING']);
    await page.clock.setSystemTime(Date.parse(ended.at) + 65 * 60_000);
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
    await expect(sessionLog.cue).toHaveText(`${WAITING} · 65 min`);
    await expect(spinner).toHaveCount(1);

    // The command's notification ends the wait and the call's run; the model carries on.
    await controller.play(environment, 'claude-1', delivered!.slice(0, 2));
    await expect(sessionLog.cue).toHaveText('Working');
    await expect(spinner).toHaveCount(0);
    await controller.play(environment, 'claude-1', delivered!.slice(2));
    await expect(sessionLog.texts.last()).toHaveText('The import is done.');
  });

  test('waits on a command its call did not put in the background, moved there at its timeout, as on one put there, until its notification', async ({
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await sessionLog.open(project, work);
    const task = { task_id: 't0example2', tool_use_id: 'toolu_import' };

    // `claude` starts the command's task in the foreground, moves it at the timeout, and answers the call.
    await controller.play(environment, 'claude-1', [
      toolUse('toolu_import', 'Bash', { command: 'scripts/import.sh', description: 'Run the import', timeout: 5000 }),
      line({ type: 'system', subtype: 'task_started', ...task, description: 'Run the import', is_backgrounded: false, task_type: 'local_bash' }),
      line({ type: 'system', subtype: 'task_updated', task_id: task.task_id, patch: { is_backgrounded: true } }),
      toolResult('toolu_import', 'Command did not complete within its 5s timeout and was moved to the background (ID: t0example2).'),
      text('moved', 'The import runs on.'),
    ]);
    // The model still works: its turn has not ended.
    await expect(sessionLog.texts).toHaveText(['The import runs on.']);
    await expect(sessionLog.cue).toHaveText('Working');

    await controller.play(environment, 'claude-1', [line({ type: 'result', subtype: 'success', is_error: false, result: 'The import runs on.' })]);
    await expect(sessionLog.cue).toHaveText(/^Waiting on a background command · Run the import · /);
    expect((await projects.work(project, work)).current_line).toMatchObject({
      state: 'background',
      task: { type: 'local_bash', description: 'Run the import' },
    });

    await controller.play(environment, 'claude-1', [line({ type: 'system', subtype: 'task_notification', ...task, status: 'completed' })]);
    await expect(sessionLog.cue).toHaveText('Working');
    await expect.poll(async () => (await projects.work(project, work)).current_line?.state).toBe('thinking');
  });

  test('shows the message of a turn the gate holds before it is sent, a Resume made elsewhere while the project is paused: in a log open through it, and in one opened again onto the Turns it read before', async ({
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

  test('shows what the server sent each turn as Pilot’s message before its reply: the brief, cut after eight lines with Show more at the end of the last, opened whole with Show less after its last word, which cuts it again, and a Resume’s before the turn it starts', async ({
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Log'), members: [me.handle!] });
    const steps = Array.from({ length: 24 }, (_, n) => `Step ${n + 1}: read the next stylesheet.`);
    // A worker's brief ends in its line break, as the server's does, which ends it on the handbook.
    const brief = `${['Survey the stylesheets.', ...steps].join('\n')}\n`;
    const work = await projects.startWork(project, { title: TITLE, brief, cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
    const { id: environment } = await projects.environment(project, work);
    await sessionLog.open(project, work);

    // The brief shows before the turn has a reply, cut after its first eight lines, Show more over
    // the end of the last, Pilot and its time under it.
    const first = sessionLog.turns.first();
    const sentText = first.getByTestId('session-log.sent.text');
    await expect(sentText).toContainText('Survey the stylesheets.');
    await expect(sessionLog.sentEnds).toHaveText([/^Pilot\s*\d\d:\d\d$/]);
    await expect(sessionLog.sentMore).toBeVisible();
    expect(await sentText.evaluate((box) => box.clientHeight / parseFloat(getComputedStyle(box).lineHeight))).toBeCloseTo(8, 1);
    const [cut, more] = [(await sentText.boundingBox())!, (await sessionLog.sentMore.boundingBox())!];
    expect(Math.abs(cut.y + cut.height - (more.y + more.height))).toBeLessThanOrEqual(1);
    expect(Math.abs(cut.x + cut.width - (more.x + more.width))).toBeLessThanOrEqual(1);

    // Opened whole, the view stays where it stood: the reader's own open moves nothing.
    await sessionLog.sentMore.click();
    await expect(sessionLog.sentMore).toHaveCount(0);
    await expect(sentText).toHaveText(`${brief} Show less`);
    await expect(sessionLog.sentLess).toBeFocused();
    expect((await sentText.boundingBox())!.y).toBeCloseTo(cut.y, 0);
    expect(await sessionLog.body.evaluate((body) => body.scrollHeight > body.clientHeight)).toBe(true);
    // Show less after its last word, on its line, not on a line of its own.
    const [whole, less] = [(await sentText.boundingBox())!, (await sessionLog.sentLess.boundingBox())!];
    expect(Math.abs(whole.y + whole.height - (less.y + less.height))).toBeLessThanOrEqual(1);
    const word = await sentText.evaluate((box) => {
      const text = Array.from(box.childNodes).filter((node): node is Text => node instanceof Text && node.data.trim() !== '').at(-1)!;
      const range = document.createRange();
      range.setStart(text, text.data.trimEnd().length - 1);
      range.setEnd(text, text.data.trimEnd().length);
      const { right, top, bottom } = range.getBoundingClientRect();
      return { right, top, bottom };
    });
    expect(less.x).toBeGreaterThan(word.right);
    expect(less.y + less.height / 2).toBeGreaterThan(word.top);
    expect(less.y + less.height / 2).toBeLessThan(word.bottom);

    // Show less cuts it again.
    await sessionLog.sentLess.click();
    await expect(sessionLog.sentLess).toHaveCount(0);
    await expect(sessionLog.sentMore).toBeFocused();
    expect((await sentText.boundingBox())!.height).toBeCloseTo(cut.height, 0);

    // Its reply follows it in the same turn.
    await controller.play(environment, 'claude-1', [text('looking', 'Looking at the stylesheets.')]);
    await expect(first.getByTestId('chat.text')).toHaveText(['Looking at the stylesheets.']);
    await expect(first.locator(':scope > *').first()).toHaveAttribute('data-testid', 'session-log.sent');

    // A Resume's message stands before the turn it starts, a short one whole with no Show more.
    await projects.stop(work);
    await expect.poll(async () => (await projects.records(work)).records.at(-1)?.kind).toBe('result');
    await projects.resume(work);
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
    await controller.play(environment, 'claude-1', [text('two', 'There are two stylesheets.')]);
    await expect(sessionLog.turns).toHaveCount(2);
    const second = sessionLog.turns.nth(1);
    await expect(second.getByTestId('session-log.sent.text')).toHaveText('continue');
    await expect(second.getByTestId('session-log.sent.text.more')).toHaveCount(0);
    await expect(second.getByTestId('chat.text')).toHaveText(['There are two stylesheets.']);
    await expect(second.locator(':scope > *').first()).toHaveAttribute('data-testid', 'session-log.sent');
    await expect(sessionLog.turnEnds).toHaveText([/^\d\d:\d\d · Stopped$/]);
  });

  test('shows each effect of its session’s calls as one line where the call ran — “Registered · inbox/<n>”, “Attached · <title>” — whether its record comes before the call’s line or after it, one whose call no record shows where its record stands, and a click goes to its item', async ({
    people,
    projects,
    controller,
    sessionLog,
    page,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await controller.putFile(environment, SURVEY_PATH, SURVEY);
    await controller.putFile(environment, NOTES_PATH, 'Bring the long pegs.\n');
    await controller.putFile(environment, ROUTE_PATH, 'North shore, then the ridge.\n');
    await sessionLog.open(project, work);

    // The call's line, then its effect: the line is the effect from then on.
    await controller.play(environment, 'claude-1', [
      text('survey', 'The survey is written.'),
      toolUse('toolu_register', 'mcp__pilot__register_document', { path: SURVEY_PATH }),
    ]);
    await expect(sessionLog.steps).toHaveCount(2);
    const survey = await projects.register(work, SURVEY_PATH, 'toolu_register');
    const registered = `Registered · inbox/${(await projects.item(project, survey)).seq}`;
    await expect(sessionLog.steps).toHaveText(['The survey is written.', registered]);
    await expect(sessionLog.tools).toHaveText([registered]);
    await controller.play(environment, 'claude-1', [toolResult('toolu_register', `{"id": "${survey}"}`)]);

    // The effect, then its call's line: it stands in its record's place until the line takes it.
    await controller.play(environment, 'claude-1', [text('notes', 'The notes go on the work item.')]);
    await expect(sessionLog.steps).toHaveCount(3);
    await projects.workerAttach(work, NOTES_PATH, { toolUseId: 'toolu_attach' });
    await expect(sessionLog.effects).toHaveText(['Attached · camp-notes.txt']);
    await controller.play(environment, 'claude-1', [
      toolUse('toolu_attach', 'mcp__pilot__attach_file', { path: NOTES_PATH }),
      toolResult('toolu_attach', '{"ids": []}'),
    ]);
    await expect(sessionLog.effects).toHaveCount(0);
    await expect(sessionLog.tools).toHaveText([registered, 'Attached · camp-notes.txt']);
    await expect(sessionLog.steps).toHaveText(['The survey is written.', registered, 'The notes go on the work item.', 'Attached · camp-notes.txt']);

    // A call whose client sent no tool-use id: its effect stands where its record does.
    await controller.play(environment, 'claude-1', [text('route', 'The route goes on the survey.')]);
    await expect(sessionLog.steps).toHaveCount(5);
    await projects.workerAttach(work, ROUTE_PATH, { to: survey });
    await expect(sessionLog.effects).toHaveText(['Attached · route.txt']);
    await expect(sessionLog.steps.last()).toHaveText('Attached · route.txt');

    await sessionLog.tools.getByRole('button', { name: registered }).click();
    await expect(page).toHaveURL(await projects.linkAt(`${projectAddress(project)}/items/${survey}`));
    await expect(sessionLog.overlay).toHaveCount(0);
  });

  test('draws a quote in a reply as a chip, nothing of its tag while it streams in, and the chip goes to what it quotes: by its path, an attachment that came in a folder', async ({
    page,
    people,
    projects,
    controller,
    sessionLog,
    overlay,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await controller.putFile(environment, '/work/Example/sketches/day1/tent.md', '# The tent\n\nThe dome is lighter.\n');
    await controller.putFile(environment, '/work/Example/sketches/route.md', '# The route\n');
    const ids = await projects.workerAttach(work, '/work/Example/sketches');
    const tent = (await projects.item(project, work)).attachments.find((attachment) => attachment.filename === 'day1/tent.md')!;
    expect(ids).toContain(tent.id);
    const path = `attachments/${tent.batch}/day1/tent.md`;
    const quote = `<quoted_path path="${path}">The tent</quoted_path path="${path}">`;
    await sessionLog.open(project, work);

    await controller.play(environment, 'claude-1', [blockStart(), delta(`The sketch: ${quote.slice(0, 50)}`)]);
    await expect(sessionLog.phantom).toHaveText('The sketch:');
    await controller.play(environment, 'claude-1', [delta(`${quote.slice(50)} shows it.`)]);
    await expect(sessionLog.phantom.getByTestId('chat.quote')).toHaveText('The tent');
    await controller.play(environment, 'claude-1', [text('sketch', `The sketch: ${quote} shows it.`)]);
    await expect(sessionLog.phantom).toHaveCount(0);
    await expect(sessionLog.texts.last()).toHaveText('The sketch: The tent shows it.');

    await sessionLog.texts.last().getByTestId('chat.quote').click();
    await expect(page).toHaveURL(await projects.linkAt(attachmentAddress(project, work, tent.id)));
    await expect(overlay.attachment.prose).toContainText('The dome is lighter.');
  });

  test('opened from a done item shows its records as they streamed and "The turn ended · <time>"; Esc closes it', async ({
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

  test('stopped by you reads "Stopped by you · <time>", and a Resume carries it on under the stopped turn', async ({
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

  test('an environment stopped under the turn names the cause in its tail', async ({ people, projects, controller, sessionLog }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment, name } = await projects.environment(project, work);
    await sessionLog.open(project, work);

    await controller.setStatus(environment, 'stopped');
    await expect.poll(async () => (await projects.work(project, work)).stopped_cause).toBe('environment_stopped');
    const stopped = await projects.work(project, work);
    await expect(sessionLog.tail).toHaveText(`${name} was stopped · ${clock(stopped.stopped_at!)}`);
    await expect(sessionLog.cue).toHaveCount(0);
  });

  test('an environment in error under the turn names it in its tail, and a Resume starts it again and carries the conversation on', async ({
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment, name } = await projects.environment(project, work);
    await sessionLog.open(project, work);
    await controller.play(environment, 'claude-1', [text('looking', 'Looking at the stylesheets.')]);
    await expect(sessionLog.texts).toHaveText(['Looking at the stylesheets.']);

    await controller.setStatus(environment, 'error');
    await expect.poll(async () => (await projects.work(project, work)).stopped_cause).toBe('environment_error');
    const stopped = await projects.work(project, work);
    await expect(sessionLog.tail).toHaveText(`${name} is in error · ${clock(stopped.stopped_at!)}`);
    await expect(sessionLog.cue).toHaveCount(0);

    // Held `starting`, so that the Resume's line shows it starts the environment, where a fresh
    // start would reset it and read "Preparing".
    await controller.settleStarts(environment, null);
    await projects.resume(work);
    await expect(sessionLog.cue).toHaveText(`Starting ${name}`);
    await controller.setStatus(environment, 'running');
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
    expect((await projects.work(project, work)).environment).toEqual({ id: environment, name });
    await controller.play(environment, 'claude-1', [text('two', 'There are two stylesheets.')]);
    await expect(sessionLog.turns).toHaveCount(2);
    await expect(sessionLog.texts).toHaveText(['Looking at the stylesheets.', 'There are two stylesheets.']);
  });

  test('an environment restarting under the turn says so in the cue, and the turn carries on in a new session', async ({
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment, name } = await projects.environment(project, work);
    await sessionLog.open(project, work);
    await controller.play(environment, 'claude-1', [text('looking', 'Looking at the stylesheets.')]);
    await expect(sessionLog.texts).toHaveText(['Looking at the stylesheets.']);

    await controller.restart(environment);
    await expect(sessionLog.cue).toHaveText(`${name} is restarting`);
    await controller.setStatus(environment, 'running');
    await expect.poll(async () => (await projects.work(project, work)).current_line?.state).toBe('thinking');
    await controller.play(environment, 'claude-1', [text('two', 'There are two stylesheets.')]);
    await expect(sessionLog.texts).toHaveText(['Looking at the stylesheets.', 'There are two stylesheets.']);
    await expect(sessionLog.turns).toHaveCount(2);
    await expect(sessionLog.turnEnds).toHaveText([/^\d\d:\d\d$/]);

    await controller.finish(environment, 'claude-1');
    await expect(sessionLog.tail).toHaveText(/^The turn ended · \d\d:\d\d$/);
  });

  test('a turn ended in error shows its reason in red over "Failed · <time>"', async ({ people, projects, controller, sessionLog }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await sessionLog.open(project, work);

    await controller.finish(environment, 'claude-1', 'error', 'The model is overloaded.');
    await expect(sessionLog.failures).toHaveText(['The model is overloaded.']);
    const result = (await projects.records(work)).records.at(-1)!;
    expect(result.kind).toBe('result');
    await expect(sessionLog.tail).toHaveText(`Failed · ${clock(result.at)}`);
    await expect(sessionLog.tail).toHaveAttribute('data-mark', 'failed');
  });

  test('a failed start shows the start’s error over "Failed"', async ({ people, projects, controller, sessionLog }) => {
    const { project, start } = await started({ people, projects }, { state: 'failed' });
    // The node at its cap refuses the create: the start fails with no environment.
    await controller.capped();
    const work = await start();
    const { error } = await projects.work(project, work);

    await sessionLog.open(project, work);
    await expect(sessionLog.failures).toHaveText([error!]);
    await expect(sessionLog.tail).toHaveText(/^Failed · \d\d:\d\d$/);
    await expect(sessionLog.title).toHaveAttribute('title', `Session ${work}`);
    await expect(sessionLog.environment).toHaveCount(0);
    // No dot without the link: none ends the line.
    await expect(sessionLog.sub).toHaveText(TITLE);
  });

  test('a held start stopped ends its turn "· Stopped", and a Resume sends it again under that turn', async ({ people, projects, sessionLog }) => {
    const { project, start } = await started({ people, projects }, { paused: true, state: 'held' });
    const work = await start();
    await sessionLog.open(project, work);
    await expect(sessionLog.cue).toHaveText('Paused');

    const stopped = await projects.stop(work);
    await expect(sessionLog.tail).toHaveText(`Stopped by you · ${clock(stopped.stopped_at!)}`);
    // C13: the stop of a turn never sent is its last record.
    const last = (await projects.records(work)).records.at(-1)!;
    expect(last).toMatchObject({ kind: 'server', payload: { type: 'stopped-unsent' } });

    await projects.transition(project, 'resumed');
    await projects.resume(work);
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
    await expect(sessionLog.turns).toHaveCount(2);
    await expect(sessionLog.turnEnds).toHaveText([`${clock(last.at)} · Stopped`]);
    await expect(sessionLog.cue).toBeVisible();
  });

  test('a start the pause holds reads "Paused" in the cue, and names no environment before its take', async ({ people, projects, sessionLog }) => {
    const { project, start } = await started({ people, projects }, { paused: true, state: 'held' });
    const work = await start();

    await sessionLog.open(project, work);
    await expect(sessionLog.cue).toHaveText('Paused');
    await expect(sessionLog.tail).toHaveCount(0);
    await expect(sessionLog.title).toHaveAttribute('title', `Session ${work}`);
    await expect(sessionLog.environment).toHaveCount(0);
    await expect(sessionLog.sub).toHaveText(TITLE);
  });

  test('sticks to its end while it grows, lets go when the reader scrolls up, and sticks again once they scroll back down', async ({
    page,
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await sessionLog.open(project, work);
    const long = (n: number) => Array.from({ length: 60 }, (_, i) => `Paragraph ${i + 1} of survey ${n}.`).join('\n\n');

    await controller.play(environment, 'claude-1', [text('one', long(1))]);
    await expect(sessionLog.texts).toHaveCount(1);
    await expect.poll(async () => (await sessionLog.scroll()).fromBottom).toBeLessThanOrEqual(1);

    await sessionLog.body.hover();
    const unstuck = sessionLog.sticky(false);
    await page.mouse.wheel(0, -600);
    await unstuck;
    await controller.play(environment, 'claude-1', [text('two', long(2))]);
    await expect(sessionLog.texts).toHaveCount(2);
    // Not pinned: the text grew under the view.
    await expect.poll(async () => (await sessionLog.scroll()).fromBottom).toBeGreaterThan(1000);

    const stuck = sessionLog.sticky(true);
    await page.mouse.wheel(0, 100_000);
    await stuck;
    await controller.play(environment, 'claude-1', [text('three', long(3))]);
    await expect(sessionLog.texts).toHaveCount(3);
    await expect.poll(async () => (await sessionLog.scroll()).fromBottom).toBeLessThanOrEqual(1);
  });

  test('lets go of its end on a drag of its drawn bar and under the wheel over the bar, what streams in after growing under the view', async ({
    page,
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await sessionLog.open(project, work);
    const long = (n: number) => Array.from({ length: 60 }, (_, i) => `Paragraph ${i + 1} of survey ${n}.`).join('\n\n');
    await controller.play(environment, 'claude-1', [text('one', long(1))]);
    await expect(sessionLog.texts).toHaveCount(1);
    await expect.poll(async () => (await sessionLog.scroll()).fromBottom).toBeLessThanOrEqual(1);
    const bar = new DrawnBar(page, sessionLog.body, 'overlay.scrollbar');

    await sessionLog.body.hover();
    const dragged = sessionLog.sticky(false);
    await bar.drag(page, -80);
    await dragged;
    await controller.play(environment, 'claude-1', [text('two', long(2))]);
    await expect(sessionLog.texts).toHaveCount(2);
    await expect.poll(async () => (await sessionLog.scroll()).fromBottom).toBeGreaterThan(1000);

    const stuck = sessionLog.sticky(true);
    await sessionLog.body.hover();
    await page.mouse.wheel(0, 100_000);
    await stuck;
    const { bar: track } = await bar.geometry();
    await page.mouse.move(track.x + track.width / 2, track.y + track.height / 2);
    const wheeled = sessionLog.sticky(false);
    await page.mouse.wheel(0, -600);
    await wheeled;
    await controller.play(environment, 'claude-1', [text('three', long(3))]);
    await expect(sessionLog.texts).toHaveCount(3);
    await expect.poll(async () => (await sessionLog.scroll()).fromBottom).toBeGreaterThan(1000);
  });

  test('at its end, opens a run of calls downward while its turn runs: the run’s line and the view stay where they stood, the end is let go, and what streams in after it grows under the view', async ({
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await sessionLog.open(project, work);
    const long = (n: number) => Array.from({ length: 60 }, (_, i) => `Paragraph ${i + 1} of survey ${n}.`).join('\n\n');
    const reads = ['a', 'b', 'c'].flatMap((name) => [
      toolUse(`toolu_${name}`, 'Read', { file_path: `/work/Example/${name}.md` }),
      toolResult(`toolu_${name}`, `Stage ${name}.`),
    ]);
    await controller.play(environment, 'claude-1', [text('one', long(1)), ...reads]);
    const closed = sessionLog.runs.getByRole('button', { expanded: false });
    // The line's running words are held a moment (C1): what the run did stands before the view is measured.
    await expect(closed).toHaveText('Read 3 files · 3 steps');
    await expect.poll(async () => (await sessionLog.scroll()).fromBottom).toBeLessThanOrEqual(1);
    const top = () => sessionLog.body.evaluate((body) => body.scrollTop);
    const lineTop = async () => (await sessionLog.runs.boundingBox())!.y;
    const [view, run] = [await top(), await lineTop()];

    const letGo = sessionLog.sticky(false);
    await closed.click();
    await letGo;
    await expect(sessionLog.tools).toHaveCount(3);
    expect(await top()).toBe(view);
    expect(Math.abs((await lineTop()) - run)).toBeLessThan(1);
    expect((await sessionLog.scroll()).fromBottom).toBeGreaterThan(32);

    // The end let go, the turn's next text grows under the view.
    await controller.play(environment, 'claude-1', [text('two', long(2))]);
    await expect(sessionLog.texts).toHaveCount(2);
    await expect.poll(async () => (await sessionLog.scroll()).fromBottom).toBeGreaterThan(1000);
    expect(await top()).toBe(view);
    expect(Math.abs((await lineTop()) - run)).toBeLessThan(1);
  });

  test('draws a call’s line in one colour, its code in the mono face: the muted words’, and a failed call’s the destructive words’ throughout', async ({
    page,
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await sessionLog.open(project, work);
    // Each call stands between two texts, a line of its own.
    await controller.play(environment, 'claude-1', [
      text('look', 'Looking.'),
      toolUse('toolu_read', 'Read', { file_path: '/work/Example/README.md' }),
      toolResult('toolu_read', '# Example'),
      text('tree', 'Now the tree.'),
      toolUse('toolu_status', 'Bash', { command: 'git status --short' }),
      toolResult('toolu_status', 'fatal: not a git repository', true),
      text('none', 'It is no repository.'),
    ]);
    await expect(sessionLog.tools).toHaveText(['Read …/Example/README.md', 'Ran git status --short — failed']);
    const [read, failed] = [sessionLog.tools.first(), sessionLog.tools.last()];
    await expect(read.locator('.mono')).toHaveText('…/Example/README.md');
    await expect(failed.locator('.mono')).toHaveText('git status --short');

    // The mouse off the lines: one under it takes the foreground.
    await page.mouse.move(0, 0);
    const [muted, destructive] = await Promise.all([
      cssColour(page, 'hsl(var(--muted-foreground))'),
      cssColour(page, 'hsl(var(--destructive-text))'),
    ]);
    for (const [call, colour] of [
      [read, muted],
      [failed, destructive],
    ] as const) {
      await expect(call.getByRole('button')).toHaveCSS('color', colour);
      await expect(call.locator('.mono')).toHaveCSS('color', colour);
      await expect(call.locator('.mono')).toHaveCSS('font-family', /monospace/);
    }
  });

  test('stays at its end when its view gets shorter, as under the keyboard or in a window made shorter; a reader who scrolled away keeps their place', async ({
    page,
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await sessionLog.open(project, work);
    const long = Array.from({ length: 60 }, (_, i) => `Paragraph ${i + 1} of the survey.`).join('\n\n');
    await controller.play(environment, 'claude-1', [text('one', long)]);
    await expect(sessionLog.texts).toHaveCount(1);
    const view = () => sessionLog.body.evaluate((body) => ({ height: body.clientHeight, top: body.scrollTop, fromBottom: body.scrollHeight - body.scrollTop - body.clientHeight }));
    await expect.poll(async () => (await view()).fromBottom).toBeLessThanOrEqual(1);
    const { width, height } = page.viewportSize()!;
    const tall = (await view()).height;

    await page.setViewportSize({ width, height: height - 200 });
    await expect.poll(async () => (await view()).height).toBeLessThan(tall);
    await expect.poll(async () => (await view()).fromBottom).toBeLessThanOrEqual(1);
    await page.setViewportSize({ width, height });
    await expect.poll(async () => (await view()).height).toBe(tall);
    await expect.poll(async () => (await view()).fromBottom).toBeLessThanOrEqual(1);

    await sessionLog.body.hover();
    const unstuck = sessionLog.sticky(false);
    await page.mouse.wheel(0, -600);
    await unstuck;
    const before = await view();
    await page.setViewportSize({ width, height: height - 200 });
    await expect.poll(async () => (await view()).height).toBeLessThan(tall);
    await page.evaluate(() => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn))));
    const after = await view();
    expect(after.top).toBe(before.top);
    expect(after.fromBottom).toBe(before.fromBottom + (before.height - after.height));
  });

  test('an address that names no work item of the project reads "The session log did not load"', async ({
    page,
    people,
    projects,
    sessionLog,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Log'), members: [me.handle!] });

    await page.goto(sessionLogAddress(project, randomUUID()));
    await expect(sessionLog.failed).toHaveText('The session log did not load.');
  });

  test('a debrief’s address of a done work item whose session gave none, or of no work item of the project, reads "The debrief did not load"', async ({
    page,
    people,
    projects,
    controller,
    debrief,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await controller.finish(environment, 'claude-1');
    await expect.poll(async () => (await projects.item(project, work)).done?.cause).toBe('turn_ended');

    await page.goto(debriefAddress(project, work));
    await expect(debrief.failed).toHaveText('The debrief did not load.');
    await page.goto(debriefAddress(project, randomUUID()));
    await expect(debrief.failed).toHaveText('The debrief did not load.');
  });
});

/** A document long enough to be a card on the timeline. */
const card = (title: string) =>
  `---\ntitle: ${title}\n---\n\n${Array.from({ length: 12 }, (_, i) => `Paragraph ${i + 1} of ${title}, long enough to wrap onto a second line of the card.`).join('\n\n')}\n`;

/** The vertical middle of a box. */
const middle = (box: { y: number; height: number }) => box.y + box.height / 2;

test.describe('Off a phone, the session log’s popover', () => {
  // Tall enough that the timeline's last lines stand clear of the popover over it.
  test.use({ viewport: { width: 1280, height: 1200 } });

  test('lies over the timeline in one place and of one size whichever item it opens from — 90 % of the column’s text width, centred on it and between the stage’s top and bottom, at most 560 px high — and does not scroll with it; it has no Discuss, its title is bold, its cross is level with the title, closes it and adds no entry to the history', async ({
    page,
    people,
    projects,
    timeline,
    sessionLog,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Popover'), members: [me.handle!] });
    for (const title of ['Alpha', 'Bravo', 'Charlie', 'Delta', 'Echo', 'Foxtrot']) await projects.place(project, { kind: 'document', title, text: card(title) });
    const first = await projects.startWork(project, { title: TITLE, brief: 'Survey the stylesheets.', cwd: '/work/Example' });
    const second = await projects.startWork(project, { title: 'Surveying the scripts', brief: 'Survey the scripts.', cwd: '/work/Example' });
    await timeline.open(project);
    const entries = await page.evaluate(() => history.length);

    await timeline.item(first).work.sessionLog.click();
    await expect(page).toHaveURL(sessionLogAddress(project, first));
    await expect(sessionLog.item).toHaveText(TITLE);
    await expect(sessionLog.link).toHaveCount(0);
    await expect(sessionLog.discuss).toHaveCount(0);
    await expect(timeline.root).not.toHaveAttribute('inert');
    const stage = (await timeline.root.locator('xpath=..').boundingBox())!;
    const column = (await timeline.root.locator('.feed-inner').boundingBox())!;
    const box = (await sessionLog.overlay.boundingBox())!;
    expect(box.width).toBeCloseTo(0.9 * (column.width - 48), 0);
    expect(box.x + box.width / 2).toBeCloseTo(column.x + column.width / 2, 0);
    expect(box.height).toBeCloseTo(Math.min(560, stage.height - 32), 0);
    expect(box.height).toBe(560);
    expect(middle(box)).toBeCloseTo(middle(stage), 0);

    // The timeline scrolls under it, and it stays where it is.
    const scrolled = await timeline.root.evaluate((feed) => {
      const before = feed.scrollTop;
      feed.scrollTop = 0;
      return before - feed.scrollTop;
    });
    expect(scrolled).toBeGreaterThan(200);
    expect(await sessionLog.overlay.boundingBox()).toEqual(box);

    expect(await sessionLog.title.evaluate((title) => getComputedStyle(title).fontWeight)).toBe('600');
    const [title, close] = [(await sessionLog.title.boundingBox())!, (await sessionLog.close.boundingBox())!];
    expect(Math.abs(middle(close) - middle(title))).toBeLessThanOrEqual(1);

    await sessionLog.close.click();
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(project));
    expect(await page.evaluate(() => history.length)).toBe(entries);

    await timeline.item(second).work.sessionLog.click();
    await expect(sessionLog.item).toHaveText('Surveying the scripts');
    expect(await sessionLog.overlay.boundingBox()).toEqual(box);
  });

  test('gives way to a done work item’s debrief at its Debrief, in its place and of its frame, with no entry in the history, its own head carrying no Debrief; the Debrief again closes it, the item’s Open shows the log in its place again, and Esc gives the focus back to the Debrief', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    sessionLog,
    debrief,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Popover'), members: [me.handle!] });
    const work = await startIn(projects, project, 'running');
    const { id: environment } = await projects.environment(project, work);
    await projects.debrief(work, 'It went well, if slowly.');
    await controller.finish(environment, 'claude-1');
    await expect.poll(async () => (await projects.item(project, work)).done?.cause).toBe('turn_ended');
    await timeline.open(project);
    const item = timeline.item(work);
    const entries = await page.evaluate(() => history.length);

    await item.line.hover();
    await item.open.click();
    await expect(sessionLog.log).toBeVisible();
    await expect(sessionLog.debrief).toHaveCount(0);
    const frame = (await sessionLog.overlay.boundingBox())!;

    await item.debrief.click();
    await expect(page).toHaveURL(debriefAddress(project, work));
    await expect(debrief.text).toHaveText('It went well, if slowly.');
    await expect(sessionLog.log).toHaveCount(0);
    expect(await debrief.overlay.boundingBox()).toEqual(frame);
    await expect(timeline.root).not.toHaveAttribute('inert');
    expect(await page.evaluate(() => history.length)).toBe(entries);

    await item.line.hover();
    await item.open.click();
    await expect(page).toHaveURL(sessionLogAddress(project, work));
    await expect(sessionLog.log).toBeVisible();

    await item.debrief.click();
    await expect(debrief.text).toBeVisible();
    await item.debrief.click();
    await expect(debrief.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(project));

    await item.debrief.focus();
    await page.keyboard.press('Enter');
    await expect(debrief.overlay).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(debrief.overlay).toHaveCount(0);
    await expect(item.debrief).toBeFocused();

    await item.debrief.click();
    await debrief.close.click();
    await expect(debrief.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(project));
    expect(await page.evaluate(() => history.length)).toBe(entries);
  });

  test('closes on a press outside it, the press doing what it does, and on its own button; another item’s button shows that item’s log in its place; Esc gives the focus back to the button that opened it', async ({
    page,
    people,
    projects,
    timeline,
    panel,
    sessionLog,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Popover'), members: [me.handle!] });
    // Enough above the items that the timeline, opened at its end, has them under the popover's foot.
    for (let index = 0; index < 10; index += 1) {
      await projects.place(project, { kind: 'notice', title: `Notice ${index + 1}`, text: 'A notice that takes\n\na few lines.\n' });
    }
    const first = await projects.startWork(project, { title: TITLE, brief: 'Survey the stylesheets.', cwd: '/work/Example' });
    const second = await projects.startWork(project, { title: 'Surveying the scripts', brief: 'Survey the scripts.', cwd: '/work/Example' });
    await timeline.open(project);
    const [one, two] = [timeline.item(first).work.sessionLog, timeline.item(second).work.sessionLog];

    await one.click();
    await expect(sessionLog.item).toHaveText(TITLE);
    await two.click();
    await expect(page).toHaveURL(sessionLogAddress(project, second));
    await expect(sessionLog.item).toHaveText('Surveying the scripts');
    await two.click();
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(project));

    await one.click();
    await expect(sessionLog.overlay).toBeVisible();
    await panel.documentsTab.click();
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(project));
    await expect(panel.documentsTab).toHaveAttribute('aria-selected', 'true');
    await expect(panel.documentsTab).toBeFocused();

    await one.click();
    await expect(sessionLog.overlay).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(one).toBeFocused();
  });

  test('leaves the timeline where it was scrolled under it, closed by its cross, Esc or a press outside it, and a press on a card’s Open there opens the card', async ({
    page,
    people,
    projects,
    timeline,
    sessionLog,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Scrolled'), members: [me.handle!] });
    const cards: string[] = [];
    for (const title of ['Alpha', 'Bravo', 'Charlie', 'Delta', 'Echo', 'Foxtrot']) cards.push(await projects.place(project, { kind: 'document', title, text: card(title) }));
    const work = await projects.startWork(project, { title: TITLE, brief: 'Survey the stylesheets.', cwd: '/work/Example' });
    await timeline.open(project);
    const opener = timeline.item(work).work.sessionLog;
    // The timeline scrolled to its top under the popover, its opener off the stage.
    const toTop = () => timeline.root.evaluate((feed) => (feed.scrollTop = 0));
    const top = () => timeline.root.evaluate((feed) => feed.scrollTop);

    await opener.click();
    await toTop();
    await sessionLog.close.click();
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(opener).toBeFocused();
    expect(await top()).toBe(0);

    await opener.click();
    await toTop();
    await page.keyboard.press('Escape');
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(opener).toBeFocused();
    expect(await top()).toBe(0);

    await opener.click();
    await toTop();
    const pop = (await sessionLog.overlay.boundingBox())!;
    const stage = (await timeline.root.locator('xpath=..').boundingBox())!;
    let below: string | null = null;
    for (const id of cards) {
      const box = (await timeline.item(id).card.open.boundingBox())!;
      if (box.y > pop.y + pop.height && box.y + box.height < stage.y + stage.height) below = id;
    }
    expect(below).not.toBeNull();
    await timeline.item(below!).card.open.click();
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(project, below!)));
  });

  test('lies over the tab showing, which keeps its place in the line, in the same place as over the timeline; closing it shows the tab again at its address; another project closes it, and the row brings back the tab under it', async ({
    page,
    people,
    projects,
    projectList,
    projectHead,
    timeline,
    docTabs,
    sessionLog,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Under');
    const otherName = makeUnique('Other');
    const project = await projects.makeWithSession({ name, members: [me.handle!] });
    const other = await projects.makeWithSession({ name: otherName, members: [me.handle!] });
    const packing = await projects.place(project, { kind: 'document', title: 'Packing', text: card('Packing') });
    const work = await projects.startWork(project, { title: TITLE, brief: 'Survey the stylesheets.', cwd: '/work/Example' });
    const tab = page.locator('[data-testid="overlay"][role="tabpanel"]');
    await timeline.open(project);
    await timeline.item(packing).card.open.click();
    await expect(tab.getByTestId('overlay.title')).toHaveText('Packing');
    // Over the timeline, the tab line showing as it does over the tab.
    await docTabs.first.click();
    await timeline.item(work).work.sessionLog.click();
    const overTimeline = (await sessionLog.overlay.boundingBox())!;
    await sessionLog.close.click();
    await docTabs.document(packing).show.click();

    // Reached cold, over the tab the line showed last.
    await sessionLog.open(project, work);
    await expect(sessionLog.item).toHaveText(TITLE);
    await expect(docTabs.document(packing).show).toHaveAttribute('aria-selected', 'true');
    await expect(tab.getByTestId('overlay.title')).toHaveText('Packing');
    expect(await sessionLog.overlay.boundingBox()).toEqual(overTimeline);
    expect(
      await sessionLog.overlay.evaluate((pop) => {
        const box = pop.getBoundingClientRect();
        return pop.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2));
      }),
    ).toBe(true);

    await page.keyboard.press('Escape');
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(project, packing)));
    await expect(tab.getByTestId('overlay.title')).toHaveText('Packing');

    await page.goto(sessionLogAddress(project, work));
    await expect(sessionLog.item).toHaveText(TITLE);
    await projectList.tab(otherName).click();
    await expect(page).toHaveURL(projectAddress(other));
    await expect(projectHead.name).toHaveText(otherName);
    await expect(sessionLog.overlay).toHaveCount(0);
    await projectList.tab(name).click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(project, packing)));
    await expect(tab.getByTestId('overlay.title')).toHaveText('Packing');
    await expect(sessionLog.overlay).toHaveCount(0);
  });
});
