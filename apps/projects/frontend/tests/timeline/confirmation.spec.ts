/**
 * A confirmation (F22) through the app: its Yes, chosen on its button and saved by its block's Send
 * (F32.3), and its No with the reason as its note (F22.3), each by the person, then its done line,
 * led by the answer (F22.5). Its card is src/components/timeline/confirmation.browser.test.tsx's,
 * what its block shows and takes block-confirmation.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

const BEFORE = 'The tag is cut and the notes are written.';
const AFTER = 'The push carries two commits.';
const BLOCK = '```decision id=C1\ntype: confirmation\nproposal: Push the release to production\nbecause: auto-pilot-off\n```\n';
const CONFIRMATION = `${BEFORE}\n\n${BLOCK}\n${AFTER}\n`;

test.describe('A confirmation', () => {
  test('chooses Yes on its button and saves it on Send, its line leading with it', { tag: ['@core', '@wire'] }, async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Yes'), members: [me.handle!] });
    const confirmation = await projects.place(id, { kind: 'confirmation', title: 'Ship 1.2?', text: CONFIRMATION });
    await timeline.open(id);
    const item = timeline.item(confirmation);
    const { confirm } = item;
    await expect(item.why).toHaveText('Auto pilot off');
    await expect(confirm.proposal).toHaveText('Push the release to production');

    await confirm.yes.click();
    // A press only chooses: nothing of it is on the record.
    await expect(confirm.yes).toHaveAttribute('data-chosen', 'true');
    await expect(item.root).toHaveAttribute('data-state', 'open');
    expect((await projects.block(id, confirmation)).answer).toBeNull();

    await confirm.answerSend.click();
    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.lineKind).toHaveAttribute('title', 'Yes');
    expect(await projects.block(id, confirmation)).toMatchObject({ answer: 'Yes', note: null, via: 'app', by: { handle: me.handle } });
  });

  test('sends No with its reason as the note, its line break kept, the line leading with it over the reason', { tag: '@wire' }, async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('No'), members: [me.handle!] });
    const confirmation = await projects.place(id, { kind: 'confirmation', title: 'Ship 1.2?', text: CONFIRMATION });
    await timeline.open(id);
    const item = timeline.item(confirmation);

    await item.confirm.no.click();
    await item.confirm.field.fill('Wait for the tests,\nthey run tonight.');
    await item.confirm.field.press('Control+Enter');

    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.lineKind).toHaveAttribute('title', 'No');
    await expect(item.said).toHaveText('Wait for the tests, they run tonight.');
    expect(await projects.block(id, confirmation)).toMatchObject({ answer: 'No', note: 'Wait for the tests,\nthey run tonight.' });
  });
});
