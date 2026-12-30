/**
 * The badge of the time a running work item still takes with no row of figures to show (F156.8), after
 * its project's name in the head and on the work item: a clock and the time left, "20 min", "1 h",
 * with no tilde, words alone that open nothing, on hover or on a press. With its figures, and longer
 * than usual, it is eta-badge.browser.test.tsx's; the rounding of the time is the backend's.
 */

import { expect, test } from 'vitest';
import { HeadEta } from '@/components/projects/project-head';
import { EtaBadge } from '@/components/shared/eta-badge';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { projectHead, runningWork } from '@/testing/project';
import { estimate } from '@/testing/timeline';

const RUN = '00000000-0000-4000-8000-0000000000b1';

/** The badge of a run with `minutes` left and no row to show, in both its places. */
const Both = ({ minutes }: { minutes: number }) => {
  const left = estimate({ minutes, step_figures: [], run_figures: null });
  return (
    <>
      <header className="feed-head">
        <h1>Camping</h1>
        <HeadEta project={projectHead({ estimate: { ...left, item_id: RUN }, running_work: [runningWork(RUN, 'Running slice 049')] })} />
      </header>
      <article className="item open">
        <div className="item-head">
          <div className="work-eta">
            <EtaBadge estimate={left} testId="timeline.work.eta" />
          </div>
        </div>
      </article>
    </>
  );
};

test('is a clock and the time left, words alone: nothing opens under the mouse or on a press', async () => {
  const screen = await mount(<Both minutes={20} />);
  const both = ['project.eta', 'timeline.work.eta'];
  for (const testId of both) {
    const [badge, pop] = [screen.getByTestId(testId), screen.getByTestId(`${testId}.pop`)];
    await expect.element(badge).toHaveTextContent('20 min');
    await expect.element(badge).toHaveRole('img');
    await expect.element(badge).toHaveAccessibleName('20 min left');
    await expect.element(badge.css('svg')).toHaveClass('lucide-clock');
    await expect.element(badge.css('svg')).not.toHaveClass('lucide-clock-alert');
    await expect.element(badge).not.toHaveClass('long');
    expect(boxOf(badge).height).toBe(22);
    await badge.hover();
    expect(pop.query()).toBeNull();
    await badge.click();
    expect(pop.query()).toBeNull();
  }

  // In hours from an hour on.
  for (const [minutes, text] of [
    [60, '1 h'],
    [180, '3 h'],
  ] as const) {
    await screen.rerender(<Both minutes={minutes} />);
    for (const testId of both) {
      await expect.element(screen.getByTestId(testId)).toHaveTextContent(text);
      await expect.element(screen.getByTestId(testId)).toHaveAccessibleName(`${text} left`);
    }
  }
});
