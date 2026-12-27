/**
 * An action of a registered document Pilot claimed (F21.6), Pilot's while the work doing it is in
 * flight, over a real run: inline its section is its held line (F31.7), "Doing it" going to that work
 * item; with every other block answered the document is Pilot's line (F13.7), and opened it reads
 * only under the gold strip, which links that work item, and whose *Stop and take over* stops the
 * work (F28.9). While the run doing it waits on the person's answer to a document it registered, the
 * strip links that document instead, and that document's Cancel ends the run (D211). Once the work
 * doing it fails, is stopped or is ended so, the action is the person's again, live, its head saying
 * Pilot's work left it undone, and their Done marks it done as any action's Done, the claim gone; a
 * note Pilot writes on it then says so (F168.8). What each part shows is the unit suite's: the held
 * line, a researched block's too, src/components/timeline/held.browser.test.tsx's, the document's
 * line item-pilots.browser.test.tsx's, the strip and its question
 * src/components/overlay/pilot-strip.browser.test.tsx's and the Cancel run-cancel.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import type { Chats } from '../support/chats';
import type { Controller } from '../support/controller';
import { makeUnique } from '../support/helpers';
import type { People } from '../support/people';
import type { Projects } from '../support/projects';
import { documentAddress } from '../support/page-objects/overlay-page';
import { addressOf } from '../support/page-objects/timeline-page';

const ROTATING = 'Rotating the CI token';
const CLAIM_NOTE = 'Pilot rotates it under the standing grant.';
const CUT_OVER_PATH = '/work/Example/cut-over.md';
const CUT_OVER_TITLE = 'The cut-over';
// A1's own section's heading, which a Cancel's button names it by.
const TOKEN = 'The CI token';
// The pass's claim, as it writes it on the action (design 3 §6.4), and a decision that waits on the person.
const CUT_OVER = `# ${CUT_OVER_TITLE}

## ${TOKEN}

\`\`\`action id=A1
answer: Pilot does it
by: agent
at: 2026-10-20T09:00:00Z
note: ${CLAIM_NOTE}
\`\`\`

## The day

\`\`\`decision id=D1
options:
  - Friday
  - Monday
\`\`\`
`;
const ASK_PATH = '/work/Example/which-token.md';
const ASK_TITLE = 'Which token goes first?';
// What the work doing the action asks the person before it goes on.
const ASK = `# ${ASK_TITLE}\n\n\`\`\`question id=Q1\n\`\`\`\n`;

interface Fixtures {
  people: People;
  projects: Projects;
  controller: Controller;
  chats: Chats;
}

/**
 * The cut-over, whose action A1 the pass claimed, registered by a work item's run in a project of the
 * signed-in person's, read at the run's end, the pass after it ended, and the work item that does A1
 * placed; answers their ids.
 */
async function claimed({ people, projects, controller, chats }: Fixtures) {
  const me = await people.signIn();
  const project = await projects.make({ name: makeUnique('Claimed'), members: [me.handle!] });
  const work = await projects.startWork(project, { title: 'Planning the cut-over', brief: 'Plan the cut-over.', cwd: '/work/Example' });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
  const { id: environment } = await projects.environment(project, work);
  await controller.putFile(environment, CUT_OVER_PATH, CUT_OVER);
  const document = await projects.register(work, CUT_OVER_PATH);
  const passed = await chats.passing(project);
  await controller.finish(environment, 'claude-1');
  await expect.poll(async () => (await projects.item(project, document)).awaiting_read).toBe(false);
  await passed();
  const rotating = await projects.startWork(project, {
    title: ROTATING,
    brief: 'Rotate the CI token.',
    cwd: '/work/Example',
    claims: [`${document}/A1`],
  });
  return { project, document, rotating };
}

/** The environment of a work item's running session, and that session's name. */
async function turnOf({ projects, controller }: Fixtures, project: string, work: string) {
  await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
  const { id: environment } = await projects.environment(project, work);
  let session = '';
  await expect
    .poll(async () => {
      session = (await controller.sessionViews(environment)).find((each) => each.working)?.name ?? '';
      return session;
    })
    .not.toBe('');
  return { environment, session };
}

/**
 * The cut-over claimed, D1 answered, and the work doing A1 registering a question to the person at
 * its turn's end, read, the pass after it ended, so that the run waits on their answer; answers the
 * ids, the question's `asking`.
 */
async function waiting(fixtures: Fixtures) {
  const { projects, controller, chats } = fixtures;
  const { project, document, rotating } = await claimed(fixtures);
  await projects.answer(document, 'D1', 'Friday');
  const { environment, session } = await turnOf(fixtures, project, rotating);
  await controller.putFile(environment, ASK_PATH, ASK);
  const asking = await projects.register(rotating, ASK_PATH);
  const passed = await chats.passing(project);
  await controller.finish(environment, session);
  await expect.poll(async () => (await projects.item(project, asking)).awaiting_read).toBe(false);
  await passed();
  await expect.poll(async () => (await projects.item(project, document)).pilots_work?.doing).toBe('waiting_on_answer');
  return { project, document, asking };
}

test.describe('A claimed action', () => {
  test('is its section’s held line inline, “Doing it” going to the work item that does it; with the other block answered the document is Pilot’s line, and opened it reads only under the strip, which links that work item', { tag: ['@core', '@flow'] }, async ({
    people,
    projects,
    controller,
    chats,
    timeline,
    overlay,
    page,
  }) => {
    const { project, document, rotating } = await claimed({ people, projects, controller, chats });
    await timeline.open(project);

    const item = timeline.item(document);
    const action = item.blockAt('A1');
    await expect(action.held.heading).toHaveText(TOKEN);
    await expect(action.held.pilots).toHaveText('Doing it');
    await expect(action.held.pulse).toBeVisible();
    await expect(action.note).toHaveText(CLAIM_NOTE);
    await action.held.pilots.click();
    await expect(page).toHaveURL(await projects.linkAt(addressOf(project, rotating)));

    // The one block it leaves open held by the work doing it, the document is Pilot's.
    await item.blockAt('D1').option('Friday').click();
    await expect(item.root).toHaveAttribute('data-state', 'pilots');
    await expect(item.pilots.root).toHaveText('Doing it');

    await overlay.open(project, document);
    await expect(overlay.strip.link).toHaveAttribute('href', addressOf(project, rotating));
    await expect(overlay.strip.stop).toBeEnabled();
    const inOverlay = overlay.blockAt('A1');
    await expect(inOverlay.done).toBeDisabled();
    // Its claim's work item too, the tab giving way to the timeline.
    await expect(inOverlay.claimWork).toHaveText(ROTATING);
    await inOverlay.claimWork.click();
    await expect(overlay.root).toHaveCount(0);
    await expect(page).toHaveURL(await projects.linkAt(addressOf(project, rotating)));
  });

  test('once the turn of the work doing it fails, it unfolds, live, with its controls, its head saying Pilot’s work left it undone, and the person’s Done closes it', { tag: '@live' }, async ({
    people,
    projects,
    controller,
    chats,
    timeline,
    deploymentSse,
  }) => {
    const fixtures = { people, projects, controller, chats };
    const { project, document, rotating } = await claimed(fixtures);
    const { environment, session } = await turnOf(fixtures, project, rotating);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(document);
    const action = item.blockAt('A1');
    await expect(action.held.line).toBeVisible();

    await controller.finish(environment, session, 'error', 'The model is overloaded.');
    await expect(action.undone).toBeVisible();
    await expect(action.held.line).toHaveCount(0);
    expect((await projects.work(project, rotating)).state).toBe('failed');
    await action.paste.fill('Rotated by hand.');
    await action.done.click();
    await expect(action.answered).toBeVisible();
    await expect(action.undone).toHaveCount(0);
    await expect(action.claim).toHaveCount(0);
  });

  test('opened while the work doing it runs, Stop and take over on its strip stops that work, and the action is the person’s, live, its head saying Pilot’s work left it undone, a note Pilot writes then saying so, its Done marking it done', { tag: '@wire' }, async ({
    people,
    projects,
    controller,
    chats,
    overlay,
    deploymentSse,
  }) => {
    const { project, document, rotating } = await claimed({ people, projects, controller, chats });
    await projects.answer(document, 'D1', 'Friday');
    await overlay.open(project, document);
    await deploymentSse.ensureConnected();
    await expect(overlay.strip.root).toHaveAttribute('data-doing', 'doing');
    const action = overlay.blockAt('A1');
    await expect(action.done).toBeDisabled();

    await overlay.strip.stop.click();
    await overlay.strip.stopAsk.yes.click();
    await expect(overlay.strip.root).toHaveCount(0);
    await expect(overlay.strip.stopAsk.root).toHaveCount(0);
    await expect(action.done).toBeEnabled();
    await expect(action.undone).toBeVisible();
    expect((await projects.work(project, rotating)).state).toBe('stopped');

    await projects.note(document, { block: 'A1', text: 'The nightly job runs at two.' });
    await expect(action.pilotsNote.text).toHaveText('The nightly job runs at two.');
    await expect(action.pilotsNote.mark).toHaveAttribute('data-late', 'true');
    await action.paste.fill('Rotated by hand.');
    await action.done.click();
    await expect(action.answered).toBeVisible();
    await expect(overlay.send).toBeEnabled();
  });

  test('while the run doing it waits on the person’s answer to a document it registered, its document opened links that document on the strip, which opens in a tab beside it; that document’s Cancel, naming the action, ends that work: it closes the document for good, and the action is the person’s, its head saying Pilot’s work left it undone', { tag: '@wire' }, async ({
    people,
    projects,
    controller,
    chats,
    timeline,
    overlay,
    docTabs,
    page,
  }) => {
    const { project, document, asking } = await waiting({ people, projects, controller, chats });

    await overlay.open(project, document);
    await expect(overlay.strip.root).toHaveAttribute('data-doing', 'waiting_on_answer');
    await expect(overlay.strip.link).toHaveText(ASK_TITLE);
    await overlay.strip.link.click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(project, asking)));
    await expect(overlay.title).toHaveText(ASK_TITLE);
    expect(await docTabs.keys()).toEqual([`document ${document}`, `document ${asking}`]);

    await expect(overlay.cancel.links).toHaveText(CUT_OVER_TITLE);
    await expect(overlay.cancel.button).toHaveText(`Cancel and take back “${TOKEN}”`);
    await overlay.cancel.button.click();
    await overlay.cancel.ask.yes.click();
    await expect(overlay.done).toBeVisible();
    await expect(overlay.cancel.button).toHaveCount(0);
    await expect(overlay.cancel.ask.root).toHaveCount(0);

    await docTabs.closeAll.click();
    await expect(timeline.item(asking).lineKind).toHaveAttribute('title', 'Cancelled');
    await expect(timeline.item(asking).undo).toHaveCount(0);
    const item = timeline.item(document);
    await expect(item.root).toHaveAttribute('data-state', 'open');
    const action = item.blockAt('A1');
    await expect(action.held.line).toHaveCount(0);
    await expect(action.undone).toBeVisible();
    await expect(action.done).toBeEnabled();
  });

  test('once the work doing it is stopped, it unfolds with its controls, its head saying Pilot’s work left it undone, and a person’s Done marks it done as any action’s, the claim gone, and the document’s answers can be sent', { tag: '@wire' }, async ({
    people,
    projects,
    controller,
    chats,
    timeline,
  }) => {
    const { project, document, rotating } = await claimed({ people, projects, controller, chats });
    await projects.stop(rotating);
    await timeline.open(project);

    const item = timeline.item(document);
    const action = item.blockAt('A1');
    await expect(action.root).toHaveClass(/\bopen\b/);
    await expect(action.undone).toHaveText('Pilot’s work left it undone');
    await expect(action.claim).toHaveCount(0);
    await expect(action.said).toHaveCount(0);
    await expect(item.segment('A1')).not.toHaveClass(/\bheld\b/);
    await action.paste.fill('Rotated by hand.');
    await action.done.click();
    await expect(action.answered).toBeVisible();
    await expect(action.undone).toHaveCount(0);
    await expect(action.claim).toHaveCount(0);
    await expect(action.said.locator('.said')).toHaveText('Done');
    await expect(action.note).toHaveText('Rotated by hand.');
    await expect(item.unsent).toBeVisible();
    const done = (await projects.item(project, document)).body!.flatMap((part) => (part.type === 'block' && part.block.id === 'A1' ? [part.block] : []));
    expect(done.map((block) => [block.claim, block.by?.kind, block.note])).toEqual([[null, 'person', 'Rotated by hand.']]);

    await item.blockAt('D1').option('Monday').click();
    await expect(item.send).toBeEnabled();
    await item.send.click();
    await expect(item.root).toHaveAttribute('data-state', 'done');
  });
});
