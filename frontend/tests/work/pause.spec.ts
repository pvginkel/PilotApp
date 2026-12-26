/**
 * What a run that finishes during its project's pause leaves (F141.4): the run is done, and Pilot's
 * read of the document it registered runs under the pause, the project *pausing* meanwhile; what the
 * read leaves is the person's then, with its notification, the project still paused. Their answer is
 * taken, and the work it continues shows "Paused" and starts at the resume. A document whose writer
 * Pilot asked is Pilot's until the resume, the run that asks him "Paused" too, and *Stop and take
 * over* makes it the person's meanwhile (F28.9).
 */

import { test, expect } from '../support/fixtures';
import type { Controller } from '../support/controller';
import { makeUnique } from '../support/helpers';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';

const TITLE = 'Surveying the camp';

// An invented line in `claude`'s shape (backend/tests/fixtures/raw/), naming its conversation, as
// every line `claude` prints does, so that the runs after it resume it.
const CONVERSATION = '2c9f6a14-5e7b-4d30-9a8c-4b1d7e3f0a65';
const WROTE = JSON.stringify({
  type: 'assistant',
  message: { id: 'msg_wrote', content: [{ type: 'text', text: 'The pitch is written and registered.' }] },
  parent_tool_use_id: null,
  session_id: CONVERSATION,
});

const PITCH_PATH = '/work/Example/pitch.md';
const PITCH = '# Where do we pitch?\n\nThe lake or the hill.\n\n```question id=Q1\n```\n';

interface Fixtures {
  people: People;
  projects: Projects;
  controller: Controller;
}

/**
 * A project of the signed-in person's, and a work item running in it that has registered the
 * document `pitch`; its `finish` ends the run's turn.
 */
async function running({ people, projects, controller }: Fixtures) {
  const me = await people.signIn();
  const name = makeUnique('Pause');
  const project = await projects.make({ name, members: [me.handle!] });
  const work = await projects.startWork(project, { title: TITLE, brief: 'Survey the camp.', cwd: '/work/Example' });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
  const { id: environment } = await projects.environment(project, work);
  await controller.putFile(environment, PITCH_PATH, PITCH);
  const pitch = await projects.register(work, PITCH_PATH);
  const finish = async () => {
    await controller.play(environment, 'claude-1', [WROTE]);
    await controller.finish(environment, 'claude-1');
  };
  return { name, project, work, pitch, finish };
}

test.describe('A document a run leaves during its project’s pause', () => {
  test('is read by Pilot under the pause, the project pausing, and comes to the person with its notification while the project stays paused; their answer is taken, and the work it continues is “Paused” until the resume', async ({
    people,
    projects,
    controller,
    chats,
    timeline,
    projectList,
    shell,
    profile,
    browserPush,
    deploymentSse,
  }) => {
    await browserPush.install();
    const { name, project, work, pitch, finish } = await running({ people, projects, controller });
    await shell.open('/profile');
    await shell.listening();
    await profile.turnDevice();
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(pitch);
    const icon = projectList.statusIcon(name);

    await projects.transition(project, 'paused');
    const pass = await chats.pass(project);
    await finish();
    await pass.running();
    await expect(timeline.item(work).root).toHaveAttribute('data-state', 'done');
    await expect(item.root).toHaveAttribute('data-state', 'pilots');
    await expect(item.pilots.root).toHaveText('Pre-ruling');
    await expect(item.pilots.pulse).toBeVisible();
    await expect(icon.root).toHaveAttribute('data-status', 'pausing');
    await expect(projectList.badge(name)).toHaveCount(0);

    await pass.end();
    await expect(item.root).toHaveAttribute('data-state', 'open');
    await expect(item.title).toHaveText('Where do we pitch?');
    await expect(icon.root).toHaveAttribute('data-status', 'paused');
    await expect(projectList.badge(name)).toHaveText('1');
    const link = await projects.linkAt(`${projectAddress(project)}/items/${pitch}`);
    await expect
      .poll(() => browserPush.pushes())
      .toEqual([expect.objectContaining({ title: name, body: 'Where do we pitch?', tag: pitch, url: new URL(link, process.env.FRONTEND_URL).href })]);

    await item.block.answerField.fill('The lake');
    await item.block.answerSend.click();
    await expect(item.root).toHaveAttribute('data-state', 'done');
    // The run's continuation: the project's other work item, Pilot's own jobs aside.
    const others = async () =>
      (await projects.timeline(project)).items.filter((each) => each.kind === 'work' && each.id !== work && !each.work?.pilots_own);
    await expect.poll(async () => (await others()).length).toBe(1);
    const continuation = timeline.item((await others())[0].id).work;
    await expect(continuation.line).toHaveAttribute('data-state', 'held');
    await expect(continuation.cue).toHaveText('Paused');
    await expect(icon.root).toHaveAttribute('data-status', 'paused');

    await projects.transition(project, 'resumed');
    await expect(continuation.line).toHaveAttribute('data-state', 'running');
  });

  test('whose writer Pilot asks waits for the resume, the run that asks him “Paused”, and Stop and take over makes it the person’s, the project still paused', async ({
    people,
    projects,
    controller,
    chats,
    timeline,
    overlay,
    projectList,
    deploymentSse,
  }) => {
    const { name, project, pitch, finish } = await running({ people, projects, controller });
    await projects.transition(project, 'paused');
    const passed = await chats.passing(project);
    await finish();
    await passed();
    await projects.askWriter(pitch, [{ block: 'Q1', question: 'Is the hill the one past the lake?' }]);
    const clarifying = await projects.clarify(pitch);

    await overlay.open(project, pitch);
    await deploymentSse.ensureConnected();
    const run = timeline.item(clarifying).work;
    await expect(run.line).toHaveAttribute('data-state', 'held');
    await expect(run.cue).toHaveText('Paused');
    await expect(timeline.item(pitch).root).toHaveAttribute('data-state', 'pilots');
    await expect(overlay.strip.root).toHaveAttribute('data-doing', 'asking_writer');
    await expect(overlay.blockAt('Q1').answerField).toBeDisabled();

    await overlay.strip.stop.click();
    await overlay.strip.stopAsk.yes.click();
    await expect(overlay.strip.root).toHaveCount(0);
    await expect(overlay.blockAt('Q1').answerField).toBeEnabled();
    await expect(run.line).toHaveAttribute('data-state', 'stopped');
    await expect(timeline.item(pitch).root).toHaveAttribute('data-state', 'open');
    await expect(projectList.statusIcon(name).root).toHaveAttribute('data-status', 'paused');
  });
});
