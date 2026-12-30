/**
 * The badge of the time a running work item still takes, on a phone (F156.8, F156.13): after the name in
 * the project's head's one line, and alone on the work item under it; a tap opens its figures, the
 * page's width under the head, the work item's title over them, and under the work item's badge, with
 * no title, the table whole in them, a long label wrapping; a tap elsewhere closes them. Longer than
 * usual, its sentence says so. The figures off a phone are
 * src/components/shared/eta-badge.browser.test.tsx's, and that they come from the server
 * tests/work/estimate.spec.ts's.
 */

import { expect, test } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { PhoneHeadFrame } from '@/components/projects/phone-head';
import { HomeArrow } from '@/components/shell/home-head';
import { Feed } from '@/components/timeline/timeline';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { InProject } from '@/testing/on-timeline';
import { projectHead, runningWork } from '@/testing/project';
import { ShellKeys } from '@/testing/shell-keys';
import { estimate, item, stepFigures, timeline, work } from '@/testing/timeline';
import { tap } from 'pilot-ui/testing/touch';
import { writes } from '@/testing/writes';

type Estimate = ReturnType<typeof estimate>;

const PHONE = { width: 390, height: 844 };
/** A phone's zoom, its page's 32 px to the window's 30. */
const PHONE_ZOOM = 32 / 30;
const ID = '00000000-0000-4000-8000-0000000000b1';
const TITLE = 'Running slice 049';

/** The project's head over its timeline, a work item running there with the estimate `left`. */
const Phone = ({ left }: { left: Estimate }) => (
  <InProject>
    <ShellKeys />
    <div className="flex h-window flex-col">
      <PhoneHeadFrame
        project={projectHead({ estimate: { ...left, item_id: ID }, running_work: [runningWork(ID, TITLE)] })}
        home={<HomeArrow tinted={false} onHome={() => undefined} />}
        warning={null}
        menu={<button type="button" className="btn btn-ghost btn-icon" aria-label="The project’s menu" />}
        onPlan={() => undefined}
      />
      <div className="stage">
        <Feed
          data={timeline([item({ id: ID, kind: 'work', form: 'work', title: TITLE, work: work({ estimate: left }) })])}
          reading={false}
          readAgain={() => Promise.resolve()}
          muted={false}
          writes={writes()}
          address={null}
          inert={false}
        />
      </div>
    </div>
  </InProject>
);

async function onPhone(left: Estimate) {
  await page.viewport(PHONE.width, PHONE.height);
  const screen = await mount(<Phone left={left} />);
  const badge = (testId: string) => ({
    badge: screen.getByTestId(testId),
    pop: screen.getByTestId(`${testId}.pop`),
    title: screen.getByTestId(`${testId}.title`),
    says: screen.getByTestId(`${testId}.says`),
    table: screen.getByTestId(`${testId}.figures`),
    steps: screen.getByTestId(`${testId}.figures.step`),
    run: screen.getByTestId(`${testId}.figures.run`),
  });
  return { bar: screen.getByTestId('project.head'), name: screen.getByTestId('project.name'), head: badge('project.eta'), item: badge('timeline.work.eta') };
}

/** A tap on the middle of an element. */
function press(locator: Locator) {
  const { left, top, width, height } = boxOf(locator);
  return tap({ x: left + width / 2, y: top + height / 2 });
}

/** The figures span the page, 8px of its own in from each side, their table whole in them, the first step's label wrapping. */
function expectFits({ pop, table, steps }: Pick<Awaited<ReturnType<typeof onPhone>>['head'], 'pop' | 'table' | 'steps'>) {
  const [whole, within] = [boxOf(pop), boxOf(table)];
  expect(Math.abs(whole.left - 8 * PHONE_ZOOM)).toBeLessThanOrEqual(1);
  expect(Math.abs(whole.right - (PHONE.width - 8 * PHONE_ZOOM))).toBeLessThanOrEqual(1);
  expect(within.left).toBeGreaterThan(whole.left);
  expect(within.right).toBeLessThan(whole.right);
  expect(boxOf(steps.first().css('th')).height).toBeGreaterThan(30);
}

test('stands after the name in the head’s one line, and alone on the work item; a tap opens its figures, each spanning the page under its badge, the table whole, a long label wrapping', async () => {
  // Two steps running, one with a label as long as one word may be.
  const long = 'a-label-the-workflow-gives-at-length-to-the-step-it-runs-now';
  const { bar, name, head, item: own } = await onPhone(
    estimate({ minutes: 30, step_figures: [stepFigures({ label: long }), stepFigures({ label: 'Step beside' })] }),
  );
  await expect.element(head.badge).toHaveTextContent('30 min');
  await expect.element(own.badge).toHaveTextContent('30 min');

  // The head's one line: the badge after the name.
  const [line, named, after] = [boxOf(bar), boxOf(name), boxOf(head.badge)];
  expect(line.height).toBeCloseTo(52 * PHONE_ZOOM, 1);
  expect(after.left).toBeGreaterThanOrEqual(named.right);
  expect(after.top).toBeGreaterThan(line.top);
  expect(after.bottom).toBeLessThan(line.bottom);
  expect(name.element().nextElementSibling!.contains(head.badge.element())).toBe(true);
  // A work item's: alone, with nothing after it.
  expect(own.badge.element().closest('.work-eta')!.childElementCount).toBe(1);

  // The head's, under it, the work item's title first.
  await expect.element(head.pop).not.toBeVisible();
  await press(head.badge);
  await expect.element(head.pop).toBeVisible();
  await expect.element(head.title).toHaveTextContent(TITLE);
  expect(textsOf(head.steps.css('th'))).toEqual([long, 'Step beside']);
  expect(textsOf(head.run.css('th, td'))).toEqual(['The run', '52 min', '1 h 10 min', '1 h 50 min']);
  expectFits(head);
  expect(boxOf(head.pop).top).toBeGreaterThanOrEqual(line.bottom);
  await press(name);
  await expect.element(head.pop).not.toBeVisible();

  // The work item's, under its badge, with no title.
  await press(own.badge);
  await expect.element(own.pop).toBeVisible();
  expect(own.title.query()).toBeNull();
  expectFits(own);
  expect(boxOf(own.pop).top).toBeGreaterThanOrEqual(boxOf(own.badge).bottom);
  await press(name);
  await expect.element(own.pop).not.toBeVisible();
});

test('longer than usual, a tap opens its sentence, naming the work item in the head', async () => {
  const quick = stepFigures({ so_far_minutes: 1, normal_minutes: 0, slow_minutes: 0, longest_minutes: 0, timings: 5 });
  const { name, head, item: own } = await onPhone(estimate({ longer_than_usual: 'outrun', step_figures: [quick], run_figures: null }));
  for (const [{ badge, pop, says }, who] of [
    [head, TITLE],
    [own, 'It'],
  ] as const) {
    await expect.element(badge).toHaveTextContent('—');
    await press(badge);
    await expect.element(says).toBeVisible();
    await expect.element(says).toHaveTextContent(`${who} has run 52 min, longer than such work usually takes: it may be stuck.`);
    await press(name);
    await expect.element(pop).not.toBeVisible();
  }
});
