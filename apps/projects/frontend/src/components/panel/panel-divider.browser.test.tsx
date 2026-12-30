/**
 * The side panel's divider (F133), beside a project's page as wide as the window leaves it: the panel
 * stands no narrower than 320 px and leaves 440 px to its left at every width that holds both, at 320
 * px where one does not, 744 px included, a width held in for want of room kept as it was; the arrow
 * keys move it, and the browser keeps it, and a page that is hidden leaves it. A draft's share of the
 * window is panel-divider-share.browser.test.tsx's, a reload tests/projects/panel.spec.ts's.
 */

import { useState } from 'react';
import { expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { PanelDivider } from '@/components/panel/panel-divider';
import { boxOf } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { mount } from '@/testing/mount';

/** The project list's width off a phone (F175.7), which the narrow width leaves to the project. */
const LIST = 300;

function Project({ list }: { list: number }) {
  const [project, setProject] = useState<HTMLDivElement | null>(null);
  return (
    <div className="flex h-window flex-col" style={{ marginLeft: list }}>
      <div ref={setProject} className="project">
        <main className="project-main" data-testid="beside" />
        <PanelDivider project={project} draft={false} />
        <aside className="panel" data-testid="panel" />
      </div>
    </div>
  );
}

test('A project’s side panel stands no narrower than 320 px and leaves 440 px to its left at every width that holds both, held at 320 px where one does not, a width held in kept as it was; the arrow keys move it', async () => {
  await page.viewport(1300, 800);
  const screen = await mount(<Project list={LIST} />);
  const divider = screen.getByTestId('panel.divider');
  const now = (value: number) => expect.element(divider).toHaveAttribute('aria-valuenow', String(value));
  const most = (value: number) => expect.element(divider).toHaveAttribute('aria-valuemax', String(value));
  const [width, left] = ['panel', 'beside'].map((testId) => () => boxOf(screen.getByTestId(testId)).width);
  /** Drags the divider `by` pixels with the mouse. */
  const drag = async (by: number) => {
    const box = boxOf(divider);
    const [x, y] = [box.left + box.width / 2, box.top + box.height / 2];
    await userEvent.pointer([{ coords: { x, y }, keys: '[MouseLeft>]' }, { coords: { x: x + by / 2, y } }, { coords: { x: x + by, y } }]);
    await userEvent.pointer('[/MouseLeft]');
  };
  await now(420);

  await drag(300);
  await now(320);
  await expect.element(divider).toHaveAttribute('aria-valuemin', '320');
  expect(width!()).toBeCloseTo(320, 0);
  await drag(-700);
  await now(560);
  await most(560);
  expect(left!()).toBeCloseTo(440, 0);

  // At 744 px the project has the whole window: it holds no 440 px beside the panel's 320, and the
  // panel stands at its least, its bounds meeting there.
  await page.viewport(744, 800);
  await screen.rerender(<Project list={0} />);
  await now(320);
  await most(320);
  expect(left!()).toBeCloseTo(424, 0);
  await drag(0);
  await page.viewport(1600, 800);
  await screen.rerender(<Project list={LIST} />);
  await now(560);
  expect(width!()).toBeCloseTo(560, 0);

  (divider.element() as HTMLElement).focus();
  await userEvent.keyboard('{ArrowLeft}');
  await now(576);
  await userEvent.keyboard('{ArrowRight}{ArrowRight}');
  await now(544);
  expect((JSON.parse(localStorage.getItem('pilot')!) as { panelWidths: { project: number } }).panelWidths.project).toBe(544);
  await screen.unmount();
  await mount(<Project list={LIST} />);
  await expect.element(page.getByTestId('panel.divider')).toHaveAttribute('aria-valuenow', '544');
});

test('In a page hidden and shown again the side panel has the width it had, held in where another window has less room', async () => {
  await page.viewport(1600, 800);
  const screen = await mount(<Project list={LIST} />);
  const divider = screen.getByTestId('panel.divider');
  await expect.element(divider).toHaveAttribute('aria-valuenow', '420');
  await hidePage();
  expect(divider.element().getAttribute('aria-valuenow')).toBe('420');
  await page.viewport(1100, 800);
  await showPage();
  await expect.element(divider).toHaveAttribute('aria-valuenow', '360');
  expect(boxOf(screen.getByTestId('panel')).width).toBeCloseTo(360, 0);
});
