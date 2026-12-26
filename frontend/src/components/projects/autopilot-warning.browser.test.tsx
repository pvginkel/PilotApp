/**
 * The switch's warning triangle in a project's head (F4.3): it stands while one of the project's work
 * items runs, starts or waits at the gate that its start briefed under the switch's other setting, its
 * words its tooltip and its name to a screen reader; none where the item was briefed as the switch
 * stands, or runs no more. On a phone it is autopilot-warning.touch.test.tsx's; that the timeline's
 * real items and the switch's press raise it, tests/work/switch-warning.spec.ts's.
 */

import { expect, test } from 'vitest';
import { SwitchWarning } from '@/components/projects/autopilot';
import type { TimelineItem } from '@/hooks/use-timeline';
import { mount } from '@/testing/mount';
import { InProject } from '@/testing/on-timeline';
import { block, item, work } from '@/testing/timeline';

type Work = NonNullable<TimelineItem['work']>;

const WARNING = 'The change applies to work started from now on: a running session keeps the grants it was briefed with';

/** The project's items: a decision, and the work item, briefed with auto pilot off unless given so. */
const items = (over: Partial<Work>): TimelineItem[] => [
  item({ id: 'decision', body: [{ type: 'block', block: block() }] }),
  item({ id: 'work', kind: 'work', form: 'work', title: 'Surveying the stylesheets', work: work(over) }),
];

test.each<{ what: string; over: Partial<Work> }>([
  { what: 'runs', over: {} },
  { what: 'starts', over: { state: 'starting', started_at: null } },
  { what: 'is held at the gate', over: { state: 'held', environment: null, started_at: null, held_reason: 'paused' } },
])('stands while a work item that $what was briefed under the other setting, and goes with the switch back and once it is over', async ({ over }) => {
  const head = (autopilot: boolean, session = over) => (
    <InProject>
      <SwitchWarning items={items(session)} autopilot={autopilot} />
    </InProject>
  );
  const screen = await mount(head(false));
  const warning = screen.getByTestId('project.autopilot.warning');
  expect(warning.query()).toBeNull();

  await screen.rerender(head(true));
  await expect.element(warning).toBeVisible();
  await expect.element(warning).toHaveAttribute('title', WARNING);
  await expect.element(warning).toHaveAttribute('aria-label', WARNING);
  await expect.element(warning).toHaveAttribute('role', 'img');

  await screen.rerender(head(false));
  expect(warning.query()).toBeNull();

  // Its turn ended, or a person stopped it: nothing briefed otherwise runs.
  for (const state of ['idle', 'stopped'] as const) {
    await screen.rerender(head(true));
    await expect.element(warning).toBeVisible();
    await screen.rerender(head(true, { ...over, state }));
    expect(warning.query(), state).toBeNull();
  }

  // Briefed with auto pilot on, it is the switch's turning off that the triangle tells of.
  await screen.rerender(head(true, { ...over, autopilot: true }));
  expect(warning.query()).toBeNull();
  await screen.rerender(head(false, { ...over, autopilot: true }));
  await expect.element(warning).toBeVisible();
});
