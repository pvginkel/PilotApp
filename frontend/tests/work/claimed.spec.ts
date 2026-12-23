/**
 * An action of a registered document Pilot claimed (F21.6), Pilot's while the work doing it is in
 * flight, running or queued at the gate: inline, its section is its held line (F31.7), "Doing it"
 * going to that work item, the claim's note under it and its segment in the plan donut's in-progress
 * colour, and opened its controls take nothing, *Send answers* waiting on it; with every other block
 * answered, the document is Pilot's line, "Doing it" going to that work item (F13.7), and opened it
 * reads only under the gold strip, its blocks drawn whole, which links that work item and offers
 * *Stop and take over*, asking first in the app's one question (F67.1), its act in the danger's
 * colour stopping that work; while the run doing it waits on the person's answer to a document it
 * registered, the strip links that document instead, with no Stop, and that document's Cancel, which
 * asks first in the same question, its act End that work, whose words name the documents it closes
 * and what it gives back (D211), ends the run, the action the person's again at once (F28.9). Once the
 * work doing it fails or is stopped, the action is the person's again, live, unfolded with its
 * controls, its head saying Pilot's work left it undone, and their Done marks it done as any
 * action's Done, the claim gone; while that work is in flight the server takes no Done on it (DB
 * 295). A block a work item researches is its held line too, "Researching" (F52.3). Pilot's note on
 * the action shows nowhere while the work holds it, nor in its document opened as Pilot's, and
 * inside it once it is the person's again, its triangle saying so of a note written since (F168.1,
 * F168.8); nor does Pilot's alert on the document while it is Pilot's (F168.6).
 */

import type { Locator } from '@playwright/test';
import { cssColour } from '../support/contrast';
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
// A decision with a recommendation that no work item holds.
const THE_HOUR = `
## The hour

\`\`\`decision id=D2
options:
  - Morning
  - Evening
recommend: Morning
\`\`\`
`;
// The pass's claim, as it writes it on the action (design 3 §6.4); `recommended`, D1 recommends a day
// and a second decision after it, which recommends an hour, waits on the person too.
const cutOver = (heading: string, recommended = false) => `# ${CUT_OVER_TITLE}

## ${heading}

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
${recommended ? 'recommend: Friday\n' : ''}\`\`\`
${recommended ? THE_HOUR : ''}`;
const ROLL_OUT_PATH = '/work/Example/roll-out.md';
const ROLL_OUT_TITLE = 'The roll-out';
// A one-ask document: its one action, under the title alone, claimed by the pass.
const ROLL_OUT = `# ${ROLL_OUT_TITLE}

\`\`\`action id=A1
answer: Pilot does it
by: agent
at: 2026-10-20T09:00:00Z
note: ${CLAIM_NOTE}
\`\`\`
`;
const ASK_PATH = '/work/Example/which-token.md';
const ASK_TITLE = 'Which token goes first?';
// What the work doing the action asks the person before it goes on.
const ASK = `# ${ASK_TITLE}\n\n\`\`\`question id=Q1\n\`\`\`\n`;
const NOTES_PATH = '/work/Example/token-notes.md';
const NOTES_TITLE = 'Where the token is used';
// A second document of the work doing the action: a report, with no ask.
const NOTES = `# ${NOTES_TITLE}\n\nJenkins and GitHub Actions.\n`;

interface Fixtures {
  people: People;
  projects: Projects;
  controller: Controller;
  chats: Chats;
}

/**
 * A document of `text`, the cut-over or another whose action A1 the pass claimed, registered by a work
 * item's run in a project of the signed-in person's, with the roll-out after it where `rollOut` says
 * so, read at the run's end, and the pass after it ended; answers their ids.
 */
async function registered({ people, projects, controller, chats }: Fixtures, text: string, rollOut = false) {
  const me = await people.signIn();
  const project = await projects.make({ name: makeUnique('Claimed'), members: [me.handle!] });
  const work = await projects.startWork(project, { title: 'Planning the cut-over', brief: 'Plan the cut-over.', cwd: '/work/Example' });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
  const { id: environment } = await projects.environment(project, work);
  await controller.putFile(environment, CUT_OVER_PATH, text);
  const document = await projects.register(work, CUT_OVER_PATH);
  const others: string[] = [];
  if (rollOut) {
    await controller.putFile(environment, ROLL_OUT_PATH, ROLL_OUT);
    others.push(await projects.register(work, ROLL_OUT_PATH));
  }
  const passed = await chats.passing(project);
  await controller.finish(environment, 'claude-1');
  for (const each of [document, ...others]) {
    await expect.poll(async () => (await projects.item(project, each)).awaiting_read).toBe(false);
  }
  await passed();
  return { project, document, others };
}

/**
 * The cut-over, A1 under `heading`, or the document of `text`, registered, the roll-out with it where
 * `rollOut` says so, and the work item that does A1 of each placed, the project paused first where
 * `paused` says so, which holds that work at the gate; answers their ids.
 */
async function claimed(fixtures: Fixtures, { heading = TOKEN, paused = false, text = cutOver(heading), rollOut = false } = {}) {
  const { projects } = fixtures;
  const { project, document, others } = await registered(fixtures, text, rollOut);
  if (paused) await projects.transition(project, 'paused');
  const rotating = await projects.startWork(project, {
    title: ROTATING,
    brief: 'Rotate the CI token.',
    cwd: '/work/Example',
    claims: [document, ...others].map((each) => `${each}/A1`),
  });
  return { project, document, rotating, others };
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

/** A segment's colour as the page draws it. */
const colourOf = (segment: Locator) => segment.evaluate((each) => getComputedStyle(each).backgroundColor);

/**
 * The cut-over claimed, the roll-out with it where `rollOut` says so, D1 answered, and the work doing
 * A1 registering a question to the person at its turn's end, read, the pass after it ended, so that
 * the run waits on their answer; with `notes`, that work registers its notes after the question, a
 * second document of the run; answers the ids, the question's `asking` and the notes' `noting`.
 */
async function waiting(fixtures: Fixtures, heading = TOKEN, rollOut = false, notes = false) {
  const { projects, controller, chats } = fixtures;
  const { project, document, rotating, others } = await claimed(fixtures, { heading, rollOut });
  await projects.answer(document, 'D1', 'Friday');
  const { environment, session } = await turnOf(fixtures, project, rotating);
  await controller.putFile(environment, ASK_PATH, ASK);
  const asking = await projects.register(rotating, ASK_PATH);
  let noting: string | null = null;
  if (notes) {
    await controller.putFile(environment, NOTES_PATH, NOTES);
    noting = await projects.register(rotating, NOTES_PATH);
  }
  const passed = await chats.passing(project);
  await controller.finish(environment, session);
  for (const each of noting === null ? [asking] : [asking, noting]) {
    await expect.poll(async () => (await projects.item(project, each)).awaiting_read).toBe(false);
  }
  await passed();
  await expect.poll(async () => (await projects.item(project, document)).pilots_work?.doing).toBe('waiting_on_answer');
  return { project, document, asking, noting, others };
}

test.describe('A claimed action', () => {
  test('is its section’s held line inline, “Doing it” going to the work item that does it, the claim’s note under it and its segment in progress, its controls taking nothing once opened and Send answers waiting on it; with the other block answered the document is Pilot’s line, “Doing it” going to that work item, and opened it reads only under the strip, its blocks drawn whole, which links that work item, with Stop and take over', { tag: '@core' }, async ({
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
    await expect(action.root).toHaveClass(/\bheld\b/);
    await expect(action.held.heading).toHaveText(TOKEN);
    await expect(action.held.pilots).toHaveText('Doing it');
    await expect(action.held.pilots).toHaveAttribute('data-doing', 'doing');
    await expect(action.held.pilots).toHaveAttribute('title', `Go to the work item: ${ROTATING}`);
    await expect(action.held.pilots.locator('.avatar')).toHaveCount(0);
    await expect(action.held.pulse).toBeVisible();
    await expect(action.note).toHaveText(CLAIM_NOTE);
    await expect(action.head).toHaveCount(0);
    await expect(action.claim).toHaveCount(0);
    await expect(action.paste).toHaveCount(0);
    await expect(item.segment('A1')).toHaveClass(/\bheld\b/);
    await expect(item.segment('A1')).toHaveAttribute('title', `${TOKEN} · Pilot is working on it`);
    expect(await colourOf(item.segment('A1'))).not.toBe(await colourOf(item.segment('D1')));
    await expect(item.unsent).toHaveCount(0);
    await expect(item.send).toBeDisabled();

    await action.held.heading.click();
    await expect(action.held.toggle).toHaveAttribute('aria-expanded', 'true');
    await expect(action.held.body).toBeVisible();
    await expect(action.paste).toBeDisabled();
    await expect(action.done).toBeDisabled();
    await action.held.toggle.click();
    await expect(action.held.body).toHaveCount(0);
    await action.held.pilots.click();
    await expect(page).toHaveURL(await projects.linkAt(addressOf(project, rotating)));
    await expect(action.held.body).toHaveCount(0);

    // The one block it leaves open held by the work doing it, the document is Pilot's.
    await item.blockAt('D1').option('Friday').click();
    await expect(item.root).toHaveAttribute('data-state', 'pilots');
    await expect(item.pilots.root).toHaveText('Doing it');
    await expect(item.pilots.root).toHaveAttribute('title', `Go to the work item: ${ROTATING}`);
    await expect(item.pilots.pulse).toBeVisible();
    await item.line.hover();
    await expect(item.open).toBeVisible();

    await overlay.open(project, document);
    await expect(overlay.strip.root).toHaveAttribute('data-doing', 'doing');
    await expect(overlay.strip.text).toHaveText(`Pilot does what is open here in ${ROTATING}; its Done comes with the result.`);
    await expect(overlay.strip.link).toHaveAttribute('href', addressOf(project, rotating));
    await expect(overlay.strip.stop).toBeEnabled();
    const inOverlay = overlay.blockAt('A1');
    await expect(inOverlay.held.line).toHaveCount(0);
    await expect(inOverlay.claimWork).toHaveText(ROTATING);
    await expect(inOverlay.note).toHaveText(CLAIM_NOTE);
    await expect(inOverlay.paste).toBeDisabled();
    await expect(inOverlay.done).toBeDisabled();
    await expect(overlay.foot).toHaveCount(0);
    await inOverlay.claimWork.click();
    await expect(overlay.root).toHaveCount(0);
    await expect(page).toHaveURL(await projects.linkAt(addressOf(project, rotating)));
  });

  test('its “Doing it” pressed again lands again on the work item that does it, flashing it each time, as a press on a link of Pilot’s does (F185.6)', async ({
    people,
    projects,
    controller,
    chats,
    timeline,
    page,
  }) => {
    const { project, document, rotating } = await claimed({ people, projects, controller, chats });
    await timeline.open(project);
    const pilots = timeline.item(document).blockAt('A1').held.pilots;
    const work = timeline.item(rotating);
    const link = await projects.linkAt(addressOf(project, rotating));

    // The second press goes to the same work item, the bar holding its link since the first.
    for (let press = 0; press < 2; press += 1) {
      await expect(work.root).not.toHaveClass(/\bflash\b/);
      await pilots.click();
      await expect(work.root).toHaveClass(/\bflash\b/);
      await expect(page).toHaveURL(link);
    }
  });

  test('queued at the gate, the work doing it held by the pause, it is its held line, the dot pulsing, its controls taking nothing and its segment in progress; once that work is stopped it unfolds, live, with its controls, its head saying Pilot’s work left it undone', async ({
    people,
    projects,
    controller,
    chats,
    timeline,
    deploymentSse,
  }) => {
    const { project, document, rotating } = await claimed({ people, projects, controller, chats }, { paused: true });
    await expect.poll(async () => (await projects.work(project, rotating)).state).toBe('held');
    await timeline.open(project);
    await deploymentSse.ensureConnected();

    const item = timeline.item(document);
    const action = item.blockAt('A1');
    await expect(action.held.pilots).toHaveAttribute('data-doing', 'doing');
    await expect(action.held.pulse).toBeVisible();
    await expect(item.segment('A1')).toHaveClass(/\bheld\b/);
    await action.held.toggle.click();
    await expect(action.paste).toBeDisabled();
    await expect(action.done).toBeDisabled();

    await projects.stop(rotating);
    await expect(action.held.line).toHaveCount(0);
    await expect(action.root).toHaveClass(/\bopen\b/);
    await expect(action.undone).toHaveText('Pilot’s work left it undone');
    await expect(action.undone).toHaveAttribute('title', `${ROTATING} ended without doing it: it is yours again`);
    await expect(action.claim).toHaveCount(0);
    await expect(action.paste).toBeEnabled();
    await expect(action.done).toBeEnabled();
    await expect(item.segment('A1')).not.toHaveClass(/\bheld\b/);
    expect(await colourOf(item.segment('A1'))).toBe(await colourOf(item.segment('D1')));
  });

  test('Pilot’s note on it shows nowhere while the work doing it holds it, its document opened as Pilot’s showing none, nor Pilot’s alert, and Send answers names a block Pilot’s note differs on ahead of it; once that work is stopped the note stands inside the action and the alert in the head, the person’s again, live, and a note written since says so in its triangle', async ({
    people,
    projects,
    controller,
    chats,
    timeline,
    overlay,
    deploymentSse,
  }) => {
    const { project, document } = await registered({ people, projects, controller, chats }, cutOver(TOKEN, true));
    await projects.note(document, { block: 'A1', text: 'The token is also in the nightly job.' });
    await projects.note(document, { block: 'D1', suggested_answer: 'Monday' });
    const runner = await projects.place(project, { kind: 'question', title: 'Which runner?', text: '```question id=Q1\n```\n' });
    await projects.alert(document, { text: 'Answer which runner first: the cut-over moves the jobs to it.', awaits: `${runner}/Q1` });
    await projects.transition(project, 'paused');
    const rotating = await projects.startWork(project, {
      title: ROTATING,
      brief: 'Rotate the CI token.',
      cwd: '/work/Example',
      claims: [`${document}/A1`],
    });
    await expect.poll(async () => (await projects.work(project, rotating)).state).toBe('held');
    await timeline.open(project);

    const item = timeline.item(document);
    const action = item.blockAt('A1');
    await action.held.toggle.click();
    await expect(action.held.body).toBeVisible();
    await expect(action.pilotsNote.root).toHaveCount(0);
    await expect(item.blockAt('D1').pilotsNote.answer).toHaveText('Monday');
    await expect(item.send).toHaveAttribute('title', 'Pilot’s note on The day suggests another answer than recommended: answer it first');
    await item.blockAt('D1').option('Monday').click();
    await expect(item.send).toHaveAttribute('title', 'Pilot is working on a block of it: send once Pilot is done');

    // Every other block answered, the document is Pilot's.
    await item.blockAt('D2').option('Morning').click();
    await expect(item.root).toHaveAttribute('data-state', 'pilots');
    await overlay.open(project, document);
    await deploymentSse.ensureConnected();
    await expect(overlay.strip.root).toBeVisible();
    await expect(overlay.blockAt('A1').claimWork).toHaveText(ROTATING);
    await expect(overlay.blockAt('D1').answered).toBeVisible();
    await expect(overlay.body.getByTestId('timeline.block.pilots-note')).toHaveCount(0);
    await expect(overlay.alert.root).toHaveCount(0);

    await projects.stop(rotating);
    await expect(overlay.strip.root).toHaveCount(0);
    await expect(overlay.alert.go).toHaveText('Which runner?');
    const opened = overlay.blockAt('A1');
    await expect(opened.undone).toBeVisible();
    await expect(opened.pilotsNote.text).toHaveText('The token is also in the nightly job.');
    await expect(opened.pilotsNote.mark).toHaveAttribute('data-late', 'false');
    await expect(overlay.blockAt('D1').pilotsNote.line).toHaveText('Pilot would have answered Monday');

    await projects.note(document, { block: 'A1', text: 'The nightly job runs at two.' });
    await expect(opened.pilotsNote.text).toHaveText('The nightly job runs at two.');
    await expect(opened.pilotsNote.mark).toHaveAttribute('data-late', 'true');
    await expect(opened.pilotsNote.mark).toHaveAttribute('title', 'Pilot’s own note on this ask, not the writer’s, written since it came to you');
  });

  test('once the turn of the work doing it fails, it unfolds, live, with its controls, its head saying Pilot’s work left it undone, and the person’s Done closes it', async ({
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

  test('opened while the work doing it runs, Stop and take over on its strip asks first, its act in the danger’s colour, Cancel, Esc and a press outside leaving the work running; the act stops that work, and the action is the person’s, live, its head saying Pilot’s work left it undone, its Done marking it done', async ({
    people,
    projects,
    controller,
    chats,
    overlay,
    deploymentSse,
    page,
  }) => {
    const { project, document, rotating } = await claimed({ people, projects, controller, chats });
    await projects.answer(document, 'D1', 'Friday');
    await overlay.open(project, document);
    await deploymentSse.ensureConnected();
    await expect(overlay.strip.root).toHaveAttribute('data-doing', 'doing');
    const action = overlay.blockAt('A1');
    await expect(action.done).toBeDisabled();
    const ask = overlay.strip.stopAsk;

    await overlay.strip.stop.click();
    await expect(ask.root).toHaveText('Stop and take overCancel');
    await expect(ask.yes).toHaveClass(/\bbtn-danger\b/);
    await expect(ask.yes).toHaveAttribute('title', 'Stop Pilot’s work on it: the document is yours then');
    await expect(ask.yes.locator('svg')).toHaveClass(/\blucide-square\b/);
    await expect(ask.cancel).toBeFocused();
    await expect(overlay.strip.stop).toHaveAttribute('aria-expanded', 'true');
    const address = page.url();
    for (const dismiss of [
      () => ask.cancel.click(),
      () => page.keyboard.press('Escape'),
      // The strip's link to the work item, under the layer.
      () => overlay.strip.link.click({ force: true }),
    ]) {
      if ((await ask.root.count()) === 0) await overlay.strip.stop.click();
      await expect(ask.cancel).toBeFocused();
      await dismiss();
      await expect(ask.root).toHaveCount(0);
      await expect(overlay.strip.stop).toBeFocused();
      expect(page.url()).toBe(address);
    }
    await expect(overlay.root).toBeVisible();
    expect((await projects.work(project, rotating)).state).toBe('running');

    await overlay.strip.stop.click();
    await ask.yes.click();
    await expect(overlay.strip.root).toHaveCount(0);
    await expect(ask.root).toHaveCount(0);
    await expect(action.done).toBeEnabled();
    await expect(action.undone).toBeVisible();
    expect((await projects.work(project, rotating)).state).toBe('stopped');
    await action.paste.fill('Rotated by hand.');
    await action.done.click();
    await expect(action.answered).toBeVisible();
    await expect(overlay.send).toBeEnabled();
  });

  test('while the run doing it waits on the person’s answer to a document it registered, its document opened says so on the strip and links that document, with no Stop; that document’s Cancel, saying it is part of the work on the first and naming the action, asks first in the one question, its act End that work in the danger’s colour naming what it closes and gives back, Cancel, Esc and a press outside leaving the run as it was, and the act closes it, and the action is the person’s, live, its head saying Pilot’s work left it undone', async ({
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
    await expect(overlay.strip.text).toHaveText(`Pilot waits on your answer to ${ASK_TITLE} before it goes on with what is open here.`);
    await expect(overlay.strip.stop).toHaveCount(0);
    await expect(overlay.blockAt('A1').done).toBeDisabled();
    // Read-only in its tab; the strip's link opens the other document's beside it.
    await expect(docTabs.document(document).show).toHaveAttribute('aria-selected', 'true');
    await overlay.strip.link.click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(project, asking)));
    await expect(overlay.title).toHaveText(ASK_TITLE);
    await expect(overlay.strip.root).toHaveCount(0);
    expect(await docTabs.keys()).toEqual([`document ${document}`, `document ${asking}`]);

    await expect(overlay.cancel.line).toHaveText(`Pilot asks this as part of its work on ${CUT_OVER_TITLE}.`);
    await expect(overlay.cancel.links).toHaveAttribute('href', documentAddress(project, document));
    await expect(overlay.cancel.button).toHaveText(`Cancel and take back “${TOKEN}”`);
    // It asks first, in the one question under the button, Cancel focused: Cancel, Esc and a press
    // outside each leave the run as it was, the focus back on the button.
    const ask = overlay.cancel.ask;
    await overlay.cancel.button.click();
    await expect(ask.root).toHaveText('End that workCancel');
    await expect(ask.yes).toHaveClass(/\bbtn-danger\b/);
    await expect(ask.yes).toHaveAttribute('title', `End that work: this document closes for good, with no Undo, and “${TOKEN}” is yours again`);
    await expect(ask.yes.locator('svg')).toHaveClass(/\blucide-x\b/);
    await expect(ask.cancel).toBeFocused();
    await expect(overlay.cancel.button).toBeVisible();
    await expect(overlay.cancel.line).toBeVisible();
    await ask.cancel.click();
    await expect(ask.root).toHaveCount(0);
    await expect(overlay.cancel.button).toBeFocused();
    await overlay.cancel.button.press('Enter');
    await expect(ask.cancel).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(ask.root).toHaveCount(0);
    await expect(overlay.cancel.button).toBeFocused();
    // The line's link to the first document, under the layer.
    await overlay.cancel.button.click();
    await overlay.cancel.links.click({ force: true });
    await expect(ask.root).toHaveCount(0);
    await expect(overlay.cancel.button).toBeFocused();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(project, asking)));
    expect((await projects.item(project, asking)).done).toBeNull();
    expect((await projects.item(project, document)).pilots_work?.doing).toBe('waiting_on_answer');

    await overlay.cancel.button.click();
    await ask.yes.click();
    await expect(overlay.done).toBeVisible();
    await expect(overlay.cancel.button).toHaveCount(0);
    await expect(ask.root).toHaveCount(0);
    const cancelled = (await projects.item(project, asking)).done;
    expect([cancelled?.cause, cancelled?.undo]).toEqual(['cancelled', false]);

    await docTabs.closeAll.click();
    await expect(timeline.item(asking).root).toHaveAttribute('data-state', 'done');
    await expect(timeline.item(asking).undo).toHaveCount(0);
    // Its line leads with the cancelled mark: its kind's icon in the time's grey, a cross at its foot.
    const mark = timeline.item(asking).lineKind;
    await expect(mark).toHaveAttribute('title', 'Cancelled');
    await expect(mark).toHaveClass('kind-icon cancelled');
    await expect(mark.locator('g[mask] > svg')).toHaveClass(/\blucide-message-circle-question\b/);
    await expect(mark.locator('svg.icon > path')).toHaveAttribute('d', 'm15 15 7 7M22 15l-7 7');
    await expect(mark).toHaveCSS('color', await timeline.item(asking).lineTime.evaluate((time) => getComputedStyle(time).color));
    await expect(mark).not.toHaveCSS('color', await cssColour(page, 'hsl(var(--primary))'));
    const item = timeline.item(document);
    await expect(item.root).toHaveAttribute('data-state', 'open');
    const action = item.blockAt('A1');
    await expect(action.held.line).toHaveCount(0);
    await expect(action.undone).toBeVisible();
    await expect(action.done).toBeEnabled();
    await action.paste.fill('Rotated by hand.');
    await action.done.click();
    await expect(action.answered).toBeVisible();
    await expect(action.claim).toHaveCount(0);
  });

  test('held with the action of a one-ask document by a run that waits on the person, that run’s Cancel links both documents and names each action, the one with no section of its own by its document’s title', async ({
    people,
    projects,
    controller,
    chats,
    overlay,
  }) => {
    const { project, document, asking, others } = await waiting({ people, projects, controller, chats }, TOKEN, true);

    await overlay.open(project, asking);
    await expect(overlay.cancel.line).toHaveText(`Pilot asks this as part of its work on ${CUT_OVER_TITLE} and ${ROLL_OUT_TITLE}.`);
    await expect(overlay.cancel.links).toHaveCount(2);
    await expect(overlay.cancel.links.nth(0)).toHaveAttribute('href', documentAddress(project, document));
    await expect(overlay.cancel.links.nth(1)).toHaveAttribute('href', documentAddress(project, others[0]));
    await expect(overlay.cancel.button).toHaveText(`Cancel and take back “${TOKEN}” and “${ROLL_OUT_TITLE}”`);
    await overlay.cancel.button.click();
    await expect(overlay.cancel.ask.yes).toHaveAttribute(
      'title',
      `End that work: this document closes for good, with no Undo, and “${TOKEN}” and “${ROLL_OUT_TITLE}” are yours again`,
    );
  });

  test('the Cancel of a run that put two documents to the person names the other in its act’s words, on either, and its act closes both at once', async ({
    people,
    projects,
    controller,
    chats,
    overlay,
  }) => {
    const { project, asking, noting } = await waiting({ people, projects, controller, chats }, TOKEN, false, true);

    await overlay.open(project, noting!);
    await overlay.cancel.button.click();
    await expect(overlay.cancel.ask.yes).toHaveAttribute(
      'title',
      `End that work: this document and “${ASK_TITLE}” close for good, with no Undo, and “${TOKEN}” is yours again`,
    );
    await overlay.cancel.ask.cancel.click();

    await overlay.open(project, asking);
    await overlay.cancel.button.click();
    await expect(overlay.cancel.ask.yes).toHaveAttribute(
      'title',
      `End that work: this document and “${NOTES_TITLE}” close for good, with no Undo, and “${TOKEN}” is yours again`,
    );
    await overlay.cancel.ask.yes.click();
    await expect(overlay.done).toBeVisible();
    for (const each of [asking, noting!]) {
      expect((await projects.item(project, each)).done?.cause).toBe('cancelled');
    }
  });

  test('once the work doing it is stopped, it unfolds with its controls, its head saying Pilot’s work left it undone, and a person’s Done marks it done as any action’s, the claim gone, and the document’s answers can be sent', async ({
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

  test('folded, its document is Pilot’s line while Pilot works on it, with no fold, and folded again, live, once the work doing it is stopped and it is the person’s', async ({
    people,
    projects,
    controller,
    chats,
    timeline,
  }) => {
    const { project, document, rotating } = await claimed({ people, projects, controller, chats });
    await timeline.open(project);
    const item = timeline.item(document);
    await item.kind.click();
    await expect(item.root).toHaveAttribute('data-folded', 'true');

    // The one block it leaves open held by the work doing it, the document is Pilot's.
    await projects.answer(document, 'D1', 'Friday');
    await expect(item.root).toHaveAttribute('data-state', 'pilots');
    await expect(item.root).toHaveAttribute('data-folded', 'false');
    await expect(item.root).not.toHaveAttribute('role', 'button');
    await expect(item.pilots.root).toHaveText('Doing it');
    await expect(item.fold).toHaveCount(0);
    expect((await projects.item(project, document)).folded).toBe(true);

    await projects.stop(rotating);
    await expect(item.root).toHaveAttribute('data-state', 'open');
    await expect(item.root).toHaveAttribute('data-folded', 'true');
    await expect(item.fold).toHaveAttribute('inert', '');
    await item.root.click();
    await expect(item.root).toHaveAttribute('data-folded', 'false');
    await expect(item.blockAt('A1').undone).toHaveText('Pilot’s work left it undone');
  });

  test('alone in its document, once the work doing it is stopped, its head says Pilot’s work left it undone, over its controls', async ({
    people,
    projects,
    controller,
    chats,
    timeline,
  }) => {
    const { project, document, rotating } = await claimed({ people, projects, controller, chats }, { text: ROLL_OUT });
    await projects.stop(rotating);
    await timeline.open(project);

    const action = timeline.item(document).blockAt('A1');
    await expect(action.root).toHaveClass(/\bopen\b/);
    await expect(action.undone).toHaveText('Pilot’s work left it undone');
    await expect(action.undone).toHaveAttribute('title', `${ROTATING} ended without doing it: it is yours again`);
    await expect(action.done).toBeEnabled();
  });
});

test.describe('A researched block', () => {
  test('is its section’s held line, “Researching” going to the work item that checks its fact, its segment in progress and its controls taking nothing once opened, beside an action claimed for no work item, the person’s; with that action done and every other block recommended, Send answers waits on it', async ({
    people,
    projects,
    controller,
    chats,
    timeline,
  }) => {
    const { project, document } = await registered({ people, projects, controller, chats }, cutOver(TOKEN, true));
    const checking = await projects.startWork(project, {
      title: 'Checking the release calendar',
      brief: 'Check which day the release calendar leaves free.',
      cwd: '/work/Example',
      researches: [`${document}/D1`],
    });
    await timeline.open(project);

    const item = timeline.item(document);
    await expect(item.root).toHaveAttribute('data-state', 'open');
    const day = item.blockAt('D1');
    await expect(day.held.heading).toHaveText('The day');
    await expect(day.held.pilots).toHaveText('Researching');
    await expect(day.held.pilots).toHaveAttribute('href', addressOf(project, checking));
    await expect(item.segment('D1')).toHaveClass(/\bheld\b/);
    await day.held.toggle.click();
    await expect(day.option('Friday')).toBeDisabled();
    await expect(day.option('Monday')).toBeDisabled();

    const action = item.blockAt('A1');
    await expect(action.held.line).toHaveCount(0);
    await expect(action.undone).toHaveCount(0);
    await expect(action.claim).toContainText('Pilot does it');
    await expect(action.done).toBeEnabled();

    // D1 and D2 recommended and A1 done, only D1's hold keeps Send from sending.
    await action.paste.fill('Rotated by hand.');
    await action.done.click();
    await expect(action.answered).toBeVisible();
    await expect(item.send).toBeDisabled();
    await expect(item.send).toHaveAttribute('title', 'Pilot is working on a block of it: send once Pilot is done');
  });
});

test.describe('A claimed action on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test('while the run doing it waits on the person’s answer to a document it registered, that document’s Cancel names the action whole, its words wrapping inside the foot, a long name inside itself; its question stands inside the window, and a press outside only dismisses it', async ({
    people,
    projects,
    controller,
    chats,
    overlay,
    page,
  }) => {
    const heading = 'Rotate the CI token on Jenkins and in GitHub Actions, then set PILOT_NOTIFICATION_BRIDGE_TOKEN_REFERENCE_NAME';
    const { project, asking } = await waiting({ people, projects, controller, chats }, heading);

    await overlay.open(project, asking);
    await expect(overlay.cancel.button).toHaveText(`Cancel and take back “${heading}”`);
    const foot = (await overlay.foot.boundingBox())!;
    const button = (await overlay.cancel.button.boundingBox())!;
    expect(button.x + button.width).toBeLessThanOrEqual(foot.x + foot.width);
    expect(await overlay.cancel.button.evaluate((each) => each.scrollWidth <= each.clientWidth)).toBe(true);

    // Its question stands inside the window, its act and Cancel within it.
    const ask = overlay.cancel.ask;
    await overlay.cancel.button.click();
    await expect(ask.cancel).toBeFocused();
    for (const each of [ask.root, ask.yes, ask.cancel]) await expect(each).toBeInViewport({ ratio: 1 });
    // A press on the view's arrow back, under the layer, only dismisses it.
    const address = page.url();
    await overlay.back.click({ force: true });
    await expect(ask.root).toHaveCount(0);
    await expect(overlay.cancel.button).toBeFocused();
    expect(page.url()).toBe(address);
    expect((await projects.item(project, asking)).done).toBeNull();
  });
});
