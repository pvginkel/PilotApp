/**
 * Auto pilot's switch turning on while confirmations it would take are open (F4.2): it asks first,
 * the count the record's, and its question goes as another session turns auto pilot on; Yes answers
 * each, a confirmation item and a confirmation block in a document alike, as the person's Yes through
 * auto pilot. What the dialog says, what its No, Esc and a click beside it do, when it asks nothing,
 * and that it stands until its answer has come are
 * src/components/projects/autopilot-switch.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

const confirming = (because: string) =>
  `\`\`\`decision id=C1\ntype: confirmation\nproposal: Push the release to production\nbecause: ${because}\n\`\`\`\n`;
const RELEASE = [
  'The tag is cut and the notes are written.\n',
  '```decision id=C1\ntype: confirmation\nproposal: Tag the release\nbecause: rider\n```\n',
  '```question id=Q1\n```\n',
].join('\n');

test.describe('Auto pilot turning on', () => {
  test('asks first; Yes answers each it would take as the person’s Yes through auto pilot, in a document too', { tag: ['@core', '@wire'] }, async ({
    people,
    projects,
    projectHead,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Yes'), members: [me.handle!] });
    const off = await projects.place(id, { kind: 'confirmation', title: 'Ship 1.2?', text: confirming('auto-pilot-off') });
    const rider = await projects.place(id, { kind: 'confirmation', title: 'Push with the fix?', text: confirming('rider') });
    const kept = await projects.place(id, { kind: 'confirmation', title: 'Drop the table?', text: confirming('irreversible') });
    const release = await projects.place(id, { kind: 'document', title: 'The release', text: RELEASE });
    await timeline.open(id);
    const dialog = projectHead.autopilotDialog;

    await projectHead.autopilot.click();
    await expect(dialog.lines.first()).toHaveText('3 open confirmations ask only because auto pilot is off.');
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'false');
    // Another session turns it on: the question goes, live, and leaves them open.
    await projects.transition(id, 'autopilot_on');
    await expect(dialog.root).toHaveCount(0);
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'true');
    expect(await projects.head(id)).toMatchObject({ autopilot: true, autopilot_may_take: 3 });
    await projectHead.autopilot.click();
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'false');

    await projectHead.autopilot.click();
    await dialog.yes.click();
    await expect(dialog.root).toHaveCount(0);
    await expect(projectHead.autopilot).toHaveAttribute('aria-checked', 'true');
    await expect(projectHead.autopilot).toBeFocused();
    for (const confirmation of [off, rider]) {
      const item = timeline.item(confirmation);
      await expect(item.root).toHaveAttribute('data-state', 'done');
      await expect(item.lineKind).toHaveAttribute('title', 'Yes');
      expect(await projects.block(id, confirmation)).toMatchObject({ answer: 'Yes', via: 'autopilot', by: { handle: me.handle } });
    }
    await expect(timeline.item(release).blockAt('C1').answered).toBeVisible();
    const blocks = (await projects.item(id, release)).body!.flatMap((part) => (part.type === 'block' ? [part.block] : []));
    expect(blocks.find((block) => block.id === 'C1')).toMatchObject({ answer: 'Yes', via: 'autopilot', by: { handle: me.handle } });
    expect(blocks.find((block) => block.id === 'Q1')!.answer).toBeNull();
    await expect(timeline.item(kept).confirm.yes).toBeEnabled();
    expect((await projects.block(id, kept)).answer).toBeNull();
    expect(await projects.head(id)).toMatchObject({ autopilot: true, autopilot_may_take: 0 });
  });
});
