/**
 * A project's head off a phone (F2), whole: the name, the ticket and the repo, linked; its controls,
 * with no Discuss, Documents or handbook button (F2.3), the icons after the members; the room above
 * and below its tallest part; the members (F2.5), ringed in the head's colour, the project list's
 * tint; auto pilot's switch, one press at a time, and the Finished chip in its place (F2.6, F4.1); a
 * draft's head, its menu its one control (F46.2), and an archived project's (D012); the unattended
 * flag's icon just before the step button, a draft's before its members (F151.1). The step button is
 * steps-button.browser.test.tsx's, the plan it opens plan-popover.browser.test.tsx's and its steps'
 * notes plan-steps.browser.test.tsx's, the plan's notes plan-notes.browser.test.tsx's. That the head
 * shows what the record has, and the switch writes it, is tests/projects/project-head/project-head.spec.ts's.
 */

import { describe, expect, test, vi } from 'vitest';
import { commands, type Locator } from 'vitest/browser';
import type { ProjectHead } from '@/hooks/use-projects';
import { linker } from '@/lib/links';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { lift } from '@/testing/chips';
import { cssColour } from 'pilot-ui/testing/colours';
import { held } from 'pilot-ui/testing/held';
import { drawn } from '@/testing/item-line';
import { mount, newToasts } from '@/testing/mount';
import { newTabs } from '@/testing/new-tabs';
import { ADA, AT_PROJECT, OnTimeline } from '@/testing/on-timeline';
import { planNote, planTask } from '@/testing/plan';
import { projectHead } from '@/testing/project';
import { WholeProjectHead } from '@/testing/project-head';
import { item, prose } from '@/testing/timeline';

/** The head's width beside the lists and the side panel, in a window of 1280 px; and one that holds three members whole. */
const [WIDTH, ROOMY] = [560, 600];
const UNATTENDED = 'Unattended: Pilot creates, finishes and archives this project itself';

type Screen = Awaited<ReturnType<typeof mount>>;

/** The head by its parts. */
function partsOf(screen: Screen) {
  const head = screen.getByTestId('project.head');
  const part = (name: string) => head.getByTestId(`project.${name}`);
  return {
    head,
    name: part('name'),
    ticket: part('ticket'),
    repo: part('repo'),
    draft: part('draft'),
    archived: part('archived'),
    finished: part('finished'),
    autopilot: part('autopilot'),
    unattended: part('unattended'),
    step: part('step'),
    ring: part('step.ring'),
    members: part('members'),
    avatars: part('members').css('.avatar'),
    notesButton: part('notes.button'),
    menuButton: part('menu.button'),
    /** The test ids of its controls, its buttons and the links drawn as one, in their order. */
    controls: () => head.css('button, a.btn').elements().map((control) => (control as HTMLElement).dataset.testid),
  };
}

async function headOf(over: Partial<ProjectHead>, width = WIDTH) {
  const screen = await mount(<WholeProjectHead project={projectHead(over)} width={width} />);
  return { screen, ...partsOf(screen) };
}

const styleOf = (locator: Locator) => getComputedStyle(locator.element());
const middle = (locator: Locator) => {
  const { top, height } = boxOf(locator);
  return top + height / 2;
};

describe('The head', () => {
  test('links the name, the ticket and the repo as links that open a new tab, in the colour of the text around them', async () => {
    const link = linker({ ticket_id_pattern: '[A-Z]+-\\d+', ticket_url_template: 'https://tracker.example.com/tickets/{id}', environment_link_base_url: null, environments: [] });
    const name = 'Port to pvginkel/Example';
    const screen = await mount(<WholeProjectHead project={projectHead({ name, ticket: 'PL-7', repo: 'pvginkel/Example' })} width={WIDTH} />, { at: AT_PROJECT, link });
    const head = partsOf(screen);

    await expect.element(head.name).toHaveTextContent(name);
    await expect.element(head.ticket).toHaveTextContent('PL-7');
    await expect.element(head.repo).toHaveTextContent('pvginkel/Example');
    const ticket = head.ticket.getByRole('link', { name: 'PL-7' });
    await expect.element(ticket).toHaveAttribute('href', 'https://tracker.example.com/tickets/PL-7');
    await expect.element(ticket).toHaveAttribute('target', '_blank');
    for (const repo of [head.repo.getByRole('link'), head.name.getByRole('link', { name: 'pvginkel/Example' })]) {
      await expect.element(repo).toHaveAttribute('href', 'https://github.com/pvginkel/Example');
      await expect.element(repo).toHaveAttribute('target', '_blank');
    }

    expect(styleOf(ticket).color).toBe(styleOf(head.ticket).color);
    expect(styleOf(ticket).textDecorationLine).toBe('none');
    await ticket.hover();
    await expect.poll(() => styleOf(ticket).textDecorationLine).toBe('underline');

    // A click opens the ticket in a new tab, the project staying on screen.
    const opened = newTabs();
    await ticket.click();
    expect(opened).toEqual(['https://tracker.example.com/tickets/PL-7']);
    await expect.element(screen.getByTestId('address')).toHaveTextContent(AT_PROJECT);
  });

  test('has no Discuss, Documents or handbook button: its controls are the switch, the step button, the plan’s notes and the menu, the icons after the members', async () => {
    const head = await headOf({ tasks: [planTask('a', 'in_progress')], notes: [planNote('one')] });
    expect(head.controls()).toEqual(['project.autopilot', 'project.step', 'project.notes.button', 'project.menu.button']);
    const [members, notes, menu] = [head.members, head.notesButton, head.menuButton].map(boxOf);
    expect(notes!.left).toBeGreaterThan(members!.right);
    // Icon buttons side by side touch.
    expect(menu!.left).toBeCloseTo(notes!.right, 0);
    await expect.element(head.menuButton).toHaveAccessibleName('The project’s menu');
  });

  test('stands 10 px above and below its tallest part, the step button, its name at the scale’s large size', async () => {
    const { head, step, name } = await headOf({ tasks: [planTask('a', 'in_progress')] });
    // The step button, 32 px, the head's rule 1 px under its padding.
    const [own, button] = [boxOf(head), boxOf(step)];
    expect(button.height).toBe(32);
    expect(button.top - own.top).toBe(10);
    expect(own.bottom - 1 - button.bottom).toBe(10);
    const large = getComputedStyle(document.documentElement).getPropertyValue('--text-lg').trim();
    expect(large).toBe('16px');
    expect(styleOf(name).fontSize).toBe(large);
  });
});

test('The members show as avatars in the order they joined, overlapping by 2px, each ringed in the head’s colour, the project list’s tint', async () => {
  const members = [
    { handle: 'ben', name: 'Ben Example', initials: 'BE', avatar_slot: 2 },
    // The seventh slot's colour is the first's again.
    { handle: 'test', name: 'Test Person', initials: 'TP', avatar_slot: 9 },
    { handle: 'ada', name: 'Ada Example', initials: 'AE', avatar_slot: 1 },
  ];
  const { head, avatars } = await headOf({ members }, ROOMY);
  expect(textsOf(avatars)).toEqual(['BE', 'TP', 'AE']);
  expect(avatars.elements().map((avatar) => (avatar as HTMLElement).title)).toEqual(['Ben Example', 'Test Person', 'Ada Example']);
  expect(avatars.elements().map((avatar) => (avatar as HTMLElement).dataset.colour)).toEqual(['2', '3', '1']);
  expect(boxOf(avatars.nth(1)).left).toBeCloseTo(boxOf(avatars.nth(0)).right - 2, 1);

  for (const colorScheme of ['light', 'dark'] as const) {
    await commands.emulateMedia({ colorScheme });
    await expect.poll(() => document.documentElement.dataset.theme).toBe(colorScheme);
    const tint = cssColour('hsl(var(--side))');
    expect(styleOf(head).backgroundColor).toBe(tint);
    expect(styleOf(avatars.nth(1)).boxShadow).toBe(`${tint} 0px 0px 0px 2px`);
  }
});

describe('Auto pilot', () => {
  test('a fast double tap turns it on once: the second tap, while the first waits, does nothing, and nothing is toasted', async () => {
    const write = held();
    const onFlip = vi.fn(() => write.promise);
    const toasts = newToasts();
    const head = (autopilot: boolean) => <WholeProjectHead project={projectHead({ autopilot })} width={WIDTH} onFlip={onFlip} />;
    const screen = await mount(head(false), { toasts });
    const { autopilot } = partsOf(screen);

    await autopilot.dblClick();
    await expect.element(autopilot).toHaveAttribute('aria-checked', 'false');
    // The flip answers once the head is read again.
    await screen.rerender(head(true));
    write.resolve();
    await expect.element(autopilot).not.toHaveAttribute('aria-disabled');
    // One press that writes at a time (F148).
    expect(onFlip.mock.calls).toEqual([[{ kind: 'autopilot_on' }]]);
    await expect.element(autopilot).toHaveAttribute('aria-checked', 'true');
    for (const [kind, toast] of Object.entries(toasts)) expect(toast, kind).not.toHaveBeenCalled();
  });

  test('a finished project shows the Finished chip in the switch’s place', async () => {
    const { finished, autopilot, step } = await headOf({ state: 'finished', tasks: [planTask('a', 'done')] });
    await expect.element(finished).toHaveTextContent('Finished');
    expect(autopilot.query()).toBeNull();
    await expect.element(step).toHaveTextContent('All steps done');
  });
});

describe('A draft’s head', () => {
  test('has its name, the Draft chip, its members and its menu, its one control: no switch, step or toggle; one with no name yet reads New project', async () => {
    const named = await headOf({ state: 'draft', name: 'Camping' });
    await expect.element(named.name).toHaveTextContent('Camping');
    await expect.element(named.draft).toHaveTextContent('Draft');
    await expect.element(named.avatars).toHaveLength(1);
    expect(named.autopilot.query()).toBeNull();
    expect(named.step.query()).toBeNull();
    expect(named.controls()).toEqual(['project.menu.button']);

    await named.screen.rerender(<WholeProjectHead project={projectHead({ state: 'draft', name: null })} width={WIDTH} />);
    await expect.element(named.name).toHaveTextContent('New project');
  });

  test('its Draft chip’s word stands a pixel higher in its pill than a shared chip’s, the pill as high', async () => {
    const screen = await mount(
      <>
        <WholeProjectHead project={projectHead({ state: 'draft' })} width={WIDTH} />
        <OnTimeline>{drawn(item({ kind: 'notice', title: 'For Ada', body: [prose('A note for Ada.')], for_user: ADA }))}</OnTimeline>
      </>,
    );
    const [own, shared] = [partsOf(screen).draft, screen.getByTestId('timeline.item.for')].map((chip) => lift(chip.element()));
    expect(own!.lift - shared!.lift).toBeCloseTo(1, 1);
    expect(own!.height).toBeCloseTo(shared!.height, 1);
  });
});

test('An archived project’s head reads as it was left, marked archived, its switch not to be flipped', async () => {
  const head = await headOf({ archived: true, autopilot: true, tasks: [planTask('a', 'done'), planTask('b', 'in_progress')], notes: [planNote('kept')] });
  await expect.element(head.archived).toHaveTextContent('Archived');
  await expect.element(head.autopilot).toHaveAttribute('aria-checked', 'true');
  await expect.element(head.autopilot).toBeDisabled();
  await expect.element(head.step).toHaveTextContent('Step b');
  await expect.element(head.notesButton).toBeVisible();
});

describe('The unattended flag', () => {
  const parts = { tasks: [planTask('a', 'in_progress')], notes: [planNote('one')] };
  const ICONS = ['project.notes.button', 'project.menu.button'];

  test.each<{ what: string; over: Partial<ProjectHead>; controls: string[]; rows: number }>([
    { what: 'an open project’s', over: {}, controls: ['project.autopilot', 'project.step', ...ICONS], rows: 1 },
    { what: 'a paused one’s', over: { autopilot: true, status: 'paused' }, controls: ['project.autopilot', 'project.step', ...ICONS], rows: 1 },
    { what: 'a finished one’s', over: { state: 'finished' }, controls: ['project.step', ...ICONS], rows: 1 },
    { what: 'an archived one’s, its head in two rows', over: { archived: true }, controls: ['project.autopilot', 'project.step', ...ICONS], rows: 2 },
  ])('is an icon in the primary’s blue just before the step button, its tooltip saying what it means, never a control: $what', async ({ over, controls, rows }) => {
    const { head, unattended, step, ring, ...own } = await headOf({ name: 'Unattended-camping', unattended: true, ...parts, ...over });
    await expect.element(unattended).toHaveAttribute('title', UNATTENDED);
    await expect.element(unattended).toHaveAccessibleName(UNATTENDED);
    expect(unattended.element().textContent).toBe('');
    expect(styleOf(unattended).color).toBe(cssColour('hsl(var(--primary))'));
    await expect.element(unattended.css('svg.lucide-bot')).toBeVisible();
    expect(own.controls()).toEqual(controls);
    // In one row or two, the icon stands just before the step button, nothing between them but the
    // row's gap, level with its ring.
    expect(head.element().classList.contains('two-rows')).toBe(rows === 2);
    expect(boxOf(step).left - boxOf(unattended).right).toBeCloseTo(12, 0);
    expect(middle(unattended)).toBeCloseTo(middle(ring), 0);
  });

  test('an attended project has none', async () => {
    const { step, unattended } = await headOf(parts);
    await expect.element(step).toBeVisible();
    expect(unattended.query()).toBeNull();
  });

  test('a draft’s icon stands in the step button’s place, just before its members, its menu still its one control', async () => {
    const { draft, unattended, members, controls } = await headOf({ state: 'draft', unattended: true });
    await expect.element(unattended).toHaveAttribute('title', UNATTENDED);
    expect(controls()).toEqual(['project.menu.button']);
    const [chip, icon, avatars] = [draft, unattended, members].map(boxOf);
    expect(icon!.left).toBeGreaterThan(chip!.right);
    expect(avatars!.left - icon!.right).toBeCloseTo(12, 0);
    expect(middle(unattended)).toBeCloseTo(middle(members), 0);
  });
});
