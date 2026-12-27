/**
 * The auto pilot mark (F4.4) as the app keeps it: on an open confirmation the switch would answer
 * while the project's auto pilot is off, on its card, in a document's block and counted on a
 * document's card. An answer hides it, and so does auto pilot turned on, live. How it stands is
 * src/components/timeline/autopilot-mark.browser.test.tsx's and, in a card's head,
 * item-head.browser.test.tsx's; which confirmations carry it may-take.test.ts's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

const HANDLES_THIS = 'Auto pilot will handle this for you';

const confirming = (because: string, id = 'C1') =>
  `\`\`\`decision id=${id}\ntype: confirmation\nproposal: Push the release to production\nbecause: ${because}\n\`\`\`\n`;
const document = (...becauses: string[]) =>
  ['The tag is cut and the notes are written.\n', ...becauses.map((because, index) => confirming(because, `C${index + 1}`)), '```question id=Q1\n```\n'].join(
    '\n',
  );
const words = Array.from({ length: 160 }, (_, index) => `word${index}`).join(' ');
const long = (...becauses: string[]) => `${words}\n\n${document(...becauses)}`;

test.describe('The auto pilot mark', () => {
  test('goes once the confirmation is answered or auto pilot is on, and stands again once it is off', { tag: '@live' }, async ({
    people,
    projects,
    projectHead,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Goes'), members: [me.handle!] });
    const confirmation = await projects.place(id, { kind: 'confirmation', title: 'Ship 1.2?', text: confirming('auto-pilot-off') });
    const inline = await projects.place(id, { kind: 'document', title: 'The release', text: document('auto-pilot-off') });
    const card = await projects.place(id, { kind: 'document', title: 'The long release', text: long('auto-pilot-off', 'rider') });
    await timeline.open(id);
    const chip = timeline.item(card).card.autopilotChip;
    await expect(chip).toHaveText('2 auto pilot may take');

    await projects.answer(card, 'C1', 'Yes');
    await expect(chip).toHaveText('1 auto pilot may take');
    await expect(chip).toHaveAttribute('title', HANDLES_THIS);

    const block = timeline.item(inline).blockAt('C1');
    await expect(block.autopilotMark).toBeVisible();
    await block.yes.click();
    await expect(block.answered).toBeVisible();
    await expect(block.autopilotMark).toHaveCount(0);

    const marked = timeline.item(confirmation).autopilotMark;
    await expect(marked).toBeVisible();
    await projects.transition(id, 'autopilot_on');
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'true');
    await expect(marked).toHaveCount(0);
    await expect(chip).toHaveCount(0);
    await expect(timeline.item(confirmation).confirm.yes).toBeEnabled();

    await projects.transition(id, 'autopilot_off');
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'false');
    await expect(marked).toBeVisible();
    await expect(chip).toHaveText('1 auto pilot may take');
  });
});
