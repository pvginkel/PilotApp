/**
 * A project's head on a phone's page, one line of the record (F2.8): its name, its plan's figures and
 * notes, its members. Which parts that line has and where each stands, auto pilot's warning triangle,
 * the unattended icon and the chips among them, are
 * src/components/projects/phone-head-line.touch.test.tsx's, its members' circles, its name giving way and
 * a draft's tight-phone-head.browser.test.tsx's beside it, and a tight head off a phone
 * tight-head.browser.test.tsx's.
 */

import { test, expect } from '../../support/fixtures';
import { makeUnique } from '../../support/helpers';
import { PHONE_ZOOM } from '../../support/screen';
import { note, step, boxOf } from './support';

test.describe('The head on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test('holds the record in its one line: the arrow to the home, the name, the donut with the plan’s figures, the members, the notes’ button with the plan’s notes and the menu, with no switch or step button', { tag: '@wire' }, async ({
    people,
    projects,
    projectHead,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Line');
    const id = await projects.make({ name, members: [me.handle!, 'ada'], tasks: [step('a', 'done'), step('b', 'in_progress')], notes: [note('one')] });
    await projectHead.open(id);

    await expect(projectHead.name).toHaveText(name);
    await expect(projectHead.donut).toHaveAttribute('title', '1 of 2 steps done · in progress: Step b');
    await expect(projectHead.memberAvatars).toHaveCount(2);
    expect(await projectHead.controls()).toEqual(['shell.home-button', 'project.donut', 'project.notes.button', 'project.menu.button']);
    const [head, menu] = await Promise.all([projectHead.root, projectHead.menuButton].map(boxOf));
    expect(head.height).toBeCloseTo(52 * PHONE_ZOOM, 1);
    expect(menu.x + menu.width).toBeLessThanOrEqual(390);

    await projectHead.notesButton.tap();
    await expect(projectHead.notes.getByTestId('project.notes.list.note.summary')).toHaveText(['Summary one']);
  });
});
