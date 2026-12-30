/** A plan step on a phone's Plan tab under a finger, on a screen with no hover: one with open notes, a button as its whole row is, takes the tint while it is pressed, one without none (F3.6, F3.7). */

import { expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { PlanPage } from '@/components/projects/plan-popover';
import { boxOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { mount } from '@/testing/mount';
import { own } from '@/testing/own';
import { planNote, planTask } from '@/testing/plan';

const NO_TINT = 'rgba(0, 0, 0, 0)';

test('a step with notes in the Plan tab takes the tint while it is pressed, one without none', async () => {
  await page.viewport(390, 844);
  const tasks = [planTask('a', 'done'), planTask('b', 'in_progress', { notes: [planNote('first'), planNote('second')] })];
  const screen = await mount(
    <div className="project-main" style={{ height: 600 }}>
      <div className="phone-page" data-tab="plan">
        <PlanPage projectId={own('camping')} tasks={tasks} />
      </div>
    </div>,
  );
  for (const [index, tint] of [[1, cssColour('hsl(var(--muted))')], [0, NO_TINT]] as const) {
    const row = screen.getByTestId('project.plan.step').nth(index);
    const colour = () => getComputedStyle(row.element()).backgroundColor;
    const { left, top, width, height } = boxOf(row.css('.mark'));
    const coords = { x: left + width / 2, y: top + height / 2 };
    await userEvent.pointer({ coords });
    expect(colour()).toBe(NO_TINT);
    await userEvent.pointer({ coords, keys: '[MouseLeft>]' });
    expect(row.element().matches(':active')).toBe(true);
    expect(colour()).toBe(tint);
    await userEvent.pointer('[/MouseLeft]');
    expect(colour()).toBe(NO_TINT);
  }
});
