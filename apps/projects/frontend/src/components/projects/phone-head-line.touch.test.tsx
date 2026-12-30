/**
 * What a project's head on a phone holds in its one line (F2.8), in which order, and where: with no
 * ticket, repo, switch or step button, the donut alone (F3.7), the plan's notes opening inside the window
 * (F2.7); auto pilot's warning triangle where the switch would stand (F4.3); the unattended icon
 * (F151.1); the Finished and Archived chips, their icon alone (F2.6). Its members, a tight one and a
 * draft's are tight-phone-head.browser.test.tsx's, when the triangle stands and what a tap on it says
 * autopilot-warning.browser.test.tsx's and autopilot-warning.touch.test.tsx's, and that a phone's page
 * draws the head of the record tests/projects/project-head/tight-head.spec.ts's.
 */

import type { ReactNode } from 'react';
import { beforeEach, describe, expect, test } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { SwitchWarning } from '@/components/projects/autopilot';
import type { ProjectHead } from '@/hooks/use-projects';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { mount } from '@/testing/mount';
import { planNote, planTask } from '@/testing/plan';
import { projectHead } from '@/testing/project';
import { WholePhoneHead } from '@/testing/project-head';
import { item, work } from '@/testing/timeline';
import { tapOn } from 'pilot-ui/testing/touch';

const PHONE = { width: 390, height: 844 };
/** A phone's zoom, its page's 32 px to the window's 30. */
const PHONE_ZOOM = 32 / 30;
const UNATTENDED = 'Unattended: Pilot creates, finishes and archives this project itself';

const [ada, ben, cleo] = ['Ada', 'Ben', 'Cleo'].map((name, index) => ({
  handle: name.toLowerCase(),
  name: `${name} Example`,
  initials: `${name[0]}E`,
  avatar_slot: index + 1,
}));

/** The parts of a phone's head of the project given, with the warning triangle given. */
async function headOf(over: Partial<ProjectHead>, warning?: ReactNode) {
  const screen = await mount(<WholePhoneHead project={projectHead(over)} warning={warning} />);
  const members = screen.getByTestId('project.members');
  return {
    root: screen.getByTestId('project.head'),
    home: screen.getByTestId('shell.home-button'),
    name: screen.getByTestId('project.name'),
    ticket: screen.getByTestId('project.ticket'),
    repo: screen.getByTestId('project.repo'),
    draft: screen.getByTestId('project.draft'),
    archived: screen.getByTestId('project.archived'),
    finished: screen.getByTestId('project.finished'),
    autopilot: screen.getByTestId('project.autopilot'),
    warning: screen.getByTestId('project.autopilot.warning'),
    unattended: screen.getByTestId('project.unattended'),
    step: screen.getByTestId('project.step'),
    donut: screen.getByTestId('project.donut'),
    members,
    avatars: members.css('.avatar:not([data-testid="project.members.more"])'),
    more: screen.getByTestId('project.members.more'),
    notesButton: screen.getByTestId('project.notes.button'),
    notes: screen.getByTestId('project.notes'),
    summaries: screen.getByTestId('project.notes.list.note.summary'),
    menuButton: screen.getByTestId('project.menu.button'),
  };
}

/** The parts stand in the head's one line in the order given, each clear of the next and level with the head's middle, the last inside the window. */
function expectOneLine(root: Locator, parts: Locator[]) {
  const head = boxOf(root);
  const middle = (box: DOMRect) => box.top + box.height / 2;
  expect(head.height).toBeCloseTo(52 * PHONE_ZOOM, 1);
  const boxes = parts.map(boxOf);
  for (const [index, box] of boxes.entries()) {
    expect(middle(box), `part ${index}`).toBeCloseTo(middle(head), -1);
    if (index > 0) expect(box.left, `part ${index}`).toBeGreaterThanOrEqual(boxes[index - 1].right - 0.01);
  }
  expect(boxes.at(-1)!.right).toBeLessThanOrEqual(PHONE.width);
}

beforeEach(() => page.viewport(PHONE.width, PHONE.height));

describe('A project’s head on a phone', () => {
  test('is one line: the arrow to the home, the name, the donut alone, the members, the notes’ button and the menu, with no ticket, repo, switch or step button; the notes open inside the window', async () => {
    const { root, home, name, ticket, repo, autopilot, step, donut, members, avatars, more, notesButton, notes, summaries, menuButton } = await headOf({
      ticket: 'PL-7',
      repo: 'pvginkel/Example',
      members: [ada, ben],
      tasks: [planTask('a', 'done'), planTask('b', 'in_progress')],
      notes: [planNote('one')],
    });
    for (const absent of [ticket, repo, autopilot, step]) expect(absent.query()).toBeNull();
    expect(donut.element().textContent).toBe('');
    await expect.element(donut).toHaveAttribute('title', '1 of 2 steps done · in progress: Step b');
    await expect.element(donut).toHaveAccessibleName('The plan: 1 of 2 steps done · in progress: Step b');
    await expect.element(donut.getByTestId('project.step.ring')).toBeVisible();
    expect(textsOf(avatars)).toEqual(['AE', 'BE']);
    expect(more.query()).toBeNull();
    expectOneLine(root, [home, name, donut, members, notesButton, menuButton]);

    await tapOn(notesButton);
    await expect.element(notes).toBeVisible();
    expect(textsOf(summaries)).toEqual(['Summary one']);
    expect(boxOf(notes).left).toBeGreaterThanOrEqual(0);
    expect(boxOf(notes).right).toBeLessThanOrEqual(PHONE.width);
  });

  test('the warning triangle stands where the switch would, after the name and before the unattended icon and the donut, while work briefed under the other setting is held', async () => {
    // Held as auto pilot was on, which is off now.
    const held = item({ kind: 'work', form: 'work', title: 'Surveying', work: work({ state: 'held', environment: null, started_at: null, held_reason: 'paused', autopilot: true }) });
    const { root, name, autopilot, warning, unattended, donut, members, notesButton, menuButton } = await headOf(
      { name: 'A rather long project name that cannot fit: Camping in the hills', members: [ada, ben, cleo], unattended: true, notes: [planNote('one')] },
      <SwitchWarning items={[held]} autopilot={false} phone />,
    );
    await expect.element(warning).toBeVisible();
    expect(autopilot.query()).toBeNull();
    expect(getComputedStyle(warning.css('svg').element()).color).toBe(cssColour('hsl(var(--warning-text))'));
    expectOneLine(root, [name, warning, unattended, donut, members, notesButton, menuButton]);
  });

  test.each<{ whose: string; where: string; over: Partial<ProjectHead>; between: ['name' | 'draft', 'donut' | 'members'] }>([
    { whose: 'an open project’s', where: 'the name and the donut', over: { members: [ada, ben], tasks: [planTask('a', 'in_progress')] }, between: ['name', 'donut'] },
    { whose: 'a draft’s', where: 'its Draft chip and its members', over: { state: 'draft' }, between: ['draft', 'members'] },
  ])('$whose unattended icon stands between $where, level with the rest, its tooltip saying what it means', async ({ over, between: [before, after] }) => {
    const { root, unattended, menuButton, ...parts } = await headOf({ unattended: true, ...over });
    await expect.element(unattended).toHaveAttribute('title', UNATTENDED);
    await expect.element(unattended).toHaveAccessibleName(UNATTENDED);
    expect(getComputedStyle(unattended.element()).color).toBe(cssColour('hsl(var(--primary))'));
    expectOneLine(root, [parts[before], unattended, parts[after], menuButton]);
  });

  test.each<{ word: 'Finished' | 'Archived'; place: string; over: Partial<ProjectHead>; between: ['name' | 'finished', 'archived' | 'donut'] }>([
    { word: 'Finished', place: 'before the donut', over: { state: 'finished', tasks: [planTask('a', 'done')] }, between: ['finished', 'donut'] },
    { word: 'Archived', place: 'after the name', over: { archived: true }, between: ['name', 'archived'] },
  ])('the $word chip stands $place, its icon alone, its word on the tooltip and to a screen reader', async ({ word, over, between: [before, after] }) => {
    const { autopilot, ...parts } = await headOf(over);
    const chip = word === 'Finished' ? parts.finished : parts.archived;
    await expect.element(chip).toHaveTextContent(word);
    await expect.element(chip).toHaveAttribute('title', word);
    await expect.element(chip.css('svg')).toBeVisible();
    expect(boxOf(chip).width).toBeLessThan(30);
    expect(autopilot.query()).toBeNull();
    expect(boxOf(parts[after]).left).toBeGreaterThanOrEqual(boxOf(parts[before]).right);
  });
});
