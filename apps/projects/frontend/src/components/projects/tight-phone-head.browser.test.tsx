/**
 * A project's head on a phone, its one line (F2.8): the members two circles at most (F2.5); a tight
 * one giving way in the name alone, cut to nothing (D073); a draft's, its Draft chip's word a pixel
 * higher in its pill than a shared chip's; an archived and a finished one, the unattended icon among
 * their parts or not. That a real project's head stands so on a phone's page is
 * tests/projects/project-head/tight-head.spec.ts's, a tight head off a phone tight-head.browser.test.tsx's.
 */

import { beforeEach, describe, expect, test } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import type { ProjectHead } from '@/hooks/use-projects';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { lift } from '@/testing/chips';
import { drawn } from '@/testing/item-line';
import { mount } from '@/testing/mount';
import { ADA, OnTimeline } from '@/testing/on-timeline';
import { planNote, planTask } from '@/testing/plan';
import { projectHead } from '@/testing/project';
import { WholePhoneHead } from '@/testing/project-head';
import { item, prose } from '@/testing/timeline';

const PHONE = { width: 390, height: 844 };
/** A phone's zoom, its page's 32 px to the window's 30. */
const PHONE_ZOOM = 32 / 30;

const [ada, ben, cleo] = ['Ada', 'Ben', 'Cleo'].map((name, index) => ({
  handle: name.toLowerCase(),
  name: `${name} Example`,
  initials: `${name[0]}E`,
  avatar_slot: index + 1,
}));

/** The parts of a phone's head of the project given, and what draws the head of another in its place. */
async function headOf(over: Partial<ProjectHead>) {
  const head = (which: Partial<ProjectHead>) => <WholePhoneHead project={projectHead(which)} />;
  const screen = await mount(head(over));
  const members = screen.getByTestId('project.members');
  return {
    redraw: (next: Partial<ProjectHead>) => screen.rerender(head(next)),
    root: screen.getByTestId('project.head'),
    home: screen.getByTestId('shell.home-button'),
    name: screen.getByTestId('project.name'),
    draft: screen.getByTestId('project.draft'),
    autopilot: screen.getByTestId('project.autopilot'),
    donut: screen.getByTestId('project.donut'),
    members,
    circles: members.css('.avatar'),
    avatars: members.css('.avatar:not([data-testid="project.members.more"])'),
    more: screen.getByTestId('project.members.more'),
    notesButton: screen.getByTestId('project.notes.button'),
    menuButton: screen.getByTestId('project.menu.button'),
  };
}

const middle = (locator: Locator): number => boxOf(locator).top + boxOf(locator).height / 2;

beforeEach(() => page.viewport(PHONE.width, PHONE.height));

describe('A project’s head on a phone', () => {
  test('the members are two circles at most: the first member’s avatar, then the second’s, or a “+N” level with it, naming the rest on its tooltip and to a screen reader', async () => {
    const { redraw, avatars, circles, more } = await headOf({ members: [cleo, ada, ben] });
    expect(textsOf(avatars)).toEqual(['CE']);
    await expect.element(more).toHaveTextContent('+2');
    await expect.element(more).toHaveAttribute('title', 'Ada Example, Ben Example');
    await expect.element(more).toHaveAccessibleName('2 more: Ada Example, Ben Example');
    const [first, rest] = [avatars, more].map(boxOf);
    expect(rest.left).toBeCloseTo(first.right - 2 * PHONE_ZOOM, 1);
    expect(rest.width).toBe(first.width);
    expect([rest.top, rest.height]).toEqual([first.top, first.height]);

    await redraw({ members: [ada, ben] });
    expect(textsOf(avatars)).toEqual(['AE', 'BE']);
    expect(more.query()).toBeNull();

    await redraw({ members: [cleo] });
    expect(textsOf(circles)).toEqual(['CE']);
  });

  test('a tight head gives way in the name, cut to nothing, the arrow to the home and every other part keeping its size, the menu inside the head', async () => {
    const { root, home, name, donut, members, notesButton, menuButton } = await headOf({
      name: 'A rather long project name that cannot fit: Camping in the hills',
      ticket: 'PL-1234',
      members: [cleo, ada, ben],
      tasks: [planTask('a', 'in_progress')],
      notes: [planNote('one')],
    });
    const widths = () => [home, donut, members, notesButton, menuButton].map((part) => boxOf(part).width);
    const whole = widths();
    expect(whole[0]).toBeCloseTo(36 * PHONE_ZOOM, 1);
    expect(name.element().scrollWidth).toBeGreaterThan(name.element().clientWidth);

    // A window as wide as the rest of the head: the name gives it every pixel, down to nothing.
    const rest = Math.ceil(PHONE.width - boxOf(name).width);
    await page.viewport(rest, PHONE.height);
    await expect.poll(() => boxOf(name).width).toBeLessThan(1);
    expect(widths()).toEqual(whole);
    expect(boxOf(menuButton).right).toBeLessThanOrEqual(rest);
    expect(boxOf(root).height).toBeCloseTo(52 * PHONE_ZOOM, 1);
  });

  test('a draft’s is its arrow to the home, its name and Draft chip, its members and its menu', async () => {
    const { root, home, name, draft, autopilot, donut, members, notesButton, menuButton } = await headOf({ state: 'draft' });
    await expect.element(name).toHaveTextContent('Camping');
    await expect.element(draft).toHaveTextContent('Draft');
    for (const absent of [autopilot, donut, notesButton]) expect(absent.query()).toBeNull();
    for (const part of [home, name, draft, members, menuButton]) expect(middle(part)).toBeCloseTo(middle(root), -1);
    expect(boxOf(menuButton).right).toBeLessThanOrEqual(PHONE.width);
  });

  test.each<{ what: string; over: Partial<ProjectHead> }>([
    { what: 'an archived', over: { archived: true } },
    { what: 'a finished', over: { state: 'finished' } },
    { what: 'an archived, unattended', over: { archived: true, unattended: true } },
    { what: 'a finished, unattended', over: { state: 'finished', unattended: true } },
  ])('$what head with three members and the notes’ button holds one line, the menu inside the head', async ({ over }) => {
    const parts = { name: 'Camping in May', members: [cleo, ada, ben], tasks: [planTask('a', 'done')], notes: [planNote('one')] };
    const { root, notesButton, menuButton } = await headOf({ ...parts, ...over });
    await expect.element(notesButton).toBeVisible();
    expect(boxOf(root).height).toBeCloseTo(52 * PHONE_ZOOM, 1);
    expect(boxOf(menuButton).right).toBeLessThanOrEqual(PHONE.width);
    expect(middle(menuButton)).toBeCloseTo(middle(root), -1);
  });
});

test('A phone’s Draft chip’s word stands a pixel higher in its pill than a shared chip’s, the pill as high', async () => {
  const screen = await mount(
    <>
      <WholePhoneHead project={projectHead({ state: 'draft' })} />
      <OnTimeline>{drawn(item({ kind: 'notice', title: 'For Ada', body: [prose('A note for Ada.')], for_user: ADA }))}</OnTimeline>
    </>,
  );
  const [own, shared] = [screen.getByTestId('project.draft'), screen.getByTestId('timeline.item.for')].map((chip) => lift(chip.element()));
  expect(own.lift - shared.lift).toBeCloseTo(1, 1);
  expect(own.height).toBeCloseTo(shared.height, 1);
});
