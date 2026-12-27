/**
 * Pilot's note on a block (F168.1) through the app: taken, its answer and its note are the block's
 * own, the person's, in a document at once, in a one-ask item on its Send, kept over a reload until
 * then (F168.2); and the work it offers on an action, whose button places Pilot's job, the action
 * staying the person's, with its Done (F168.7, F59.3). What a note shows, where it stands and what
 * taking it fills is src/components/timeline/block-note.browser.test.tsx's, and its line once its
 * block is answered pilots-note.browser.test.tsx's. A claimed action's note shows nowhere while the
 * action is held (held.browser.test.tsx), and one written once it is handed back is
 * `tests/work/claimed.spec.ts`'s.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

const TENT = '```decision id=D1\noptions:\n  - Dome\n  - Tunnel\nrecommend: Dome\n```\n';
const PITCH = '```question id=Q1\ndefault: Lake Garda\n```\n';
const VAN = '```action id=A1\n```\n';
const TRIP = ['We leave on Friday.\n', '## Which tent?\n', TENT, '## Where do we pitch?\n', PITCH, '## Book the van\n', VAN].join('\n');

const WIND = 'The forecast for the weekend gives gusts of 60 km/h on the lake.';
const STAKES = 'Take the long stakes.';
const FUEL = 'Find the cheapest station on the way';
/** The job an offer's taking places (backend/app/services/job_service.py). */
const OFFERED = 'Starting the work offered on A1';
const SITE = 'The campsite has moved its gate to the east road since the writer last went.';

test.describe('Taking Pilot’s note', () => {
  test('in a document answers the block as the person’s own, its note with it', { tag: ['@core', '@wire'] }, async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Noted'), members: [me.handle!] });
    const trip = await projects.place(project, { kind: 'document', title: 'The trip', text: TRIP });
    await projects.note(trip, { text: SITE });
    await projects.note(trip, { block: 'D1', text: WIND, suggested_answer: 'Tunnel', suggested_note: STAKES });
    await timeline.open(project);

    const item = timeline.item(trip);
    await expect(item.pilotsNote.text).toHaveText(SITE);
    const tent = item.blockAt('D1');
    await expect(tent.pilotsNote.text).toHaveText(WIND);
    await tent.pilotsNote.take.click();
    await expect(tent.answered).toBeVisible();
    await expect(tent.option('Tunnel')).toHaveAttribute('data-chosen', 'true');
    await expect(tent.note).toHaveText(STAKES);
    await expect(tent.pilotsNote.line).toHaveText('Pilot would have answered Tunnel');
    const [answered] = (await projects.document(trip)).body!.flatMap((part) => (part.type === 'block' ? [part.block] : []));
    expect(answered).toMatchObject({ answer: 'Tunnel', note: STAKES, by: { kind: 'person', handle: me.handle } });
  });

  test('in a one-ask decision chooses the answer and its note, which stand after a reload and which its Send carries', { tag: '@persist' }, async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Noted'), members: [me.handle!] });
    const tent = await projects.place(project, { kind: 'decision', title: 'Which tent?', text: TENT });
    await projects.note(tent, { block: 'D1', text: WIND, suggested_answer: 'Tunnel', suggested_note: STAKES });
    await timeline.open(project);

    const { root, block } = timeline.item(tent);
    await block.pilotsNote.take.click();
    await expect(block.option('Tunnel')).toHaveAttribute('data-chosen', 'true');
    await expect(block.noteField).toHaveValue(STAKES);
    expect((await projects.block(project, tent)).answer).toBeNull();

    await timeline.open(project);
    await expect(block.option('Tunnel')).toHaveAttribute('data-chosen', 'true');
    await expect(block.noteField).toHaveValue(STAKES);
    await block.answerSend.click();
    await expect(root).toHaveAttribute('data-state', 'done');
    expect(await projects.block(project, tent)).toMatchObject({ answer: 'Tunnel', note: STAKES });
  });
});

test.describe('Pilot’s offer on an action', () => {
  test('starts the work it offers: Pilot’s job stands on the document, the note says the work started, and the action stays the person’s, unheld, with its Done', { tag: '@wire' }, async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Offered'), members: [me.handle!] });
    const trip = await projects.place(project, { kind: 'document', title: 'The trip', text: TRIP });
    await projects.note(trip, { block: 'A1', text: 'The club’s van is booked that weekend.', offer: FUEL });
    await timeline.open(project);

    const item = timeline.item(trip);
    const van = item.blockAt('A1');
    await van.pilotsNote.start.click();
    await expect(van.pilotsNote.line).toHaveText(`Started as a work item: ${FUEL}`);
    await expect(item.job.root).toContainText(OFFERED);
    expect((await projects.document(trip)).body!.flatMap((part) => (part.type === 'block' ? [part.block] : []))[2]).toMatchObject({
      answer: null,
      done: null,
      held: null,
      pilots_note: { offer_taken: true },
    });
    await van.done.click();
    await expect(van.answered).toBeVisible();
  });
});
