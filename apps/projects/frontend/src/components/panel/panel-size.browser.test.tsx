/**
 * The side panel under the UI's size, beside a project's page: at 110 % its divider stands under the
 * pointer that drags it, and its head is lined up with the project's. Its bounds and its keys at 100 %
 * are panel-divider.browser.test.tsx's, its head there panel-frame.browser.test.tsx's.
 */

import { useState } from 'react';
import { expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { useAlignedHead } from '@/components/panel/panel';
import { PanelDivider } from '@/components/panel/panel-divider';
import { StepButton } from '@/components/projects/plan-popover';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { planTask } from '@/testing/plan';
import { pickSize } from '@/testing/size';

/** The last step's zoom, 110 %. */
const ZOOM = 33 / 30;

/** A project's page beside the project list (project-head.tsx, panel.tsx). */
function Project() {
  const [project, setProject] = useState<HTMLDivElement | null>(null);
  const [head, setHead] = useState<HTMLElement | null>(null);
  const panelHead = useAlignedHead(head);
  return (
    <div className="flex h-window flex-col" style={{ marginLeft: 300 }}>
      <div ref={setProject} className="project">
        <main className="project-main">
          <header ref={setHead} className="feed-head" data-testid="head">
            <div className="head-row">
              <h1>Camping</h1>
            </div>
            <div className="head-row">
              <StepButton projectId="camping" tasks={[planTask('pitch', 'in_progress')]} />
            </div>
          </header>
        </main>
        <PanelDivider project={project} draft={false} />
        <aside className="panel" data-testid="panel">
          <div ref={panelHead} className="panel-head" role="tablist" data-testid="panel.head">
            <button type="button" role="tab" aria-selected className="ptab on">
              Chat
            </button>
          </div>
        </aside>
      </div>
    </div>
  );
}

test('at 110 % the side panel’s divider follows the pointer, and the panel’s head is lined up with the project’s', async () => {
  await page.viewport(1600, 800);
  pickSize(4);
  const screen = await mount(<Project />);
  const divider = screen.getByTestId('panel.divider');
  await expect.element(divider).toHaveAttribute('aria-valuenow', '420');
  expect(boxOf(screen.getByTestId('panel')).width).toBeCloseTo(420 * ZOOM, 0);
  const [head, panelHead] = ['head', 'panel.head'].map((testId) => boxOf(screen.getByTestId(testId)));
  expect(panelHead.y).toBeCloseTo(head.y, 0);
  expect(panelHead.height).toBeCloseTo(head.height, 0);

  // 60 px of the window are 55 of the page's at 110 %.
  const middle = () => boxOf(divider).x + boxOf(divider).width / 2;
  const from = middle();
  await userEvent.pointer([
    { coords: { x: from, y: 400 }, keys: '[MouseLeft>]' },
    ...[15, 30, 45, 60].map((by) => ({ coords: { x: from - by, y: 400 } })),
  ]);
  await expect.poll(() => Math.abs(middle() - (from - 60))).toBeLessThanOrEqual(1);
  await userEvent.pointer('[/MouseLeft]');
  await expect.element(divider).toHaveAttribute('aria-valuenow', '475');
});
