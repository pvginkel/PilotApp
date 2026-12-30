/**
 * Auto pilot's warning triangle in a phone's head (F4.3, F4.5), whose switch is in the menu: a button, a
 * tap on which shows its words, which no hover does there, in a popover under it inside the window, whole;
 * a second tap, one elsewhere and Esc close it, the triangle staying. When it stands is
 * autopilot-warning.browser.test.tsx's, and that it comes as the menu's switch turns
 * tests/work/switch-warning.spec.ts's.
 */

import type { ComponentProps } from 'react';
import { expect, test } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { SwitchWarning } from '@/components/projects/autopilot';
import { PhoneHeadFrame } from '@/components/projects/phone-head';
import { HomeArrow } from '@/components/shell/home-head';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { ADA, InProject, PROJECT_ID } from '@/testing/on-timeline';
import { ShellKeys } from '@/testing/shell-keys';
import { item, work } from '@/testing/timeline';
import { tap } from 'pilot-ui/testing/touch';

type Project = ComponentProps<typeof PhoneHeadFrame>['project'];

const WARNING = 'The change applies to work started from now on: a running session keeps the grants it was briefed with';

const member = (handle: string, initials: string, avatar_slot: number) => ({ handle, name: `${handle} Example`, initials, avatar_slot });
/** A project of three members with no plan, its auto pilot turned on. */
const PROJECT: Project = {
  id: PROJECT_ID,
  address: 'camping',
  url: 'https://pilot.example.com/projects/camping',
  name: 'Camping',
  state: 'open',
  status: 'paused',
  archived: false,
  autopilot: true,
  autopilot_may_take: 0,
  create_refusal: null,
  creator: null,
  estimate: null,
  finished_with: null,
  member: true,
  members: [member(ADA.handle, 'AE', 1), member('ben', 'BE', 2), member('cleo', 'CE', 3)],
  notes: [],
  open_items: 0,
  progress: { done: 0, in_progress: [], total: 0 },
  repo: null,
  running_work: [],
  stopped_work: [],
  tasks: [],
  ticket: null,
  unattended: false,
};
/** A held start briefed with auto pilot off. */
const HELD = item({ kind: 'work', form: 'work', title: 'Surveying the stylesheets', work: work({ state: 'held', environment: null, started_at: null, held_reason: 'paused' }) });

/** A tap on the middle of an element. */
function press(locator: Locator) {
  const { left, top, width, height } = boxOf(locator);
  return tap({ x: left + width / 2, y: top + height / 2 });
}

test('a tap on it shows its words whole in a popover under it, inside the window; a tap on it again, one elsewhere and Esc close it, the triangle staying', async () => {
  await page.viewport(390, 844);
  const screen = await mount(
    <InProject>
      <ShellKeys />
      <div className="project-main">
        <PhoneHeadFrame
          project={PROJECT}
          home={<HomeArrow tinted={false} onHome={() => undefined} />}
          warning={<SwitchWarning items={[HELD]} autopilot phone />}
          menu={<button type="button" className="btn btn-ghost btn-icon" aria-label="The project’s menu" />}
          onPlan={() => undefined}
        />
      </div>
    </InProject>,
  );
  const warning = screen.getByTestId('project.autopilot.warning');
  const words = screen.getByTestId('project.autopilot.warning.popover');

  await expect.element(warning).toHaveAccessibleName(WARNING);
  await expect.element(warning).toHaveAttribute('title', WARNING);
  expect(words.query()).toBeNull();

  await press(warning);
  await expect.element(words).toHaveTextContent(WARNING);
  const [box, triangle] = [boxOf(words), boxOf(warning)];
  expect(box.left).toBeGreaterThanOrEqual(0);
  expect(box.right).toBeLessThanOrEqual(390);
  expect(box.top).toBeGreaterThanOrEqual(triangle.bottom);
  // Its words stand whole, under the triangle.
  expect(box.left).toBeLessThan(triangle.left);
  expect(box.right).toBeGreaterThan(triangle.left);
  const body = words.css('.popover-body').element();
  expect(body.scrollHeight).toBeLessThanOrEqual(body.clientHeight);
  expect(body.scrollWidth).toBeLessThanOrEqual(body.clientWidth);

  for (const close of [() => press(warning), () => tap({ x: 100, y: 600 }), () => userEvent.keyboard('{Escape}')]) {
    if (words.query() === null) await press(warning);
    await expect.element(words).toBeVisible();
    await close();
    await expect.element(words).not.toBeInTheDocument();
    await expect.element(warning).toBeVisible();
  }
});
