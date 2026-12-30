/**
 * The side panel's divider, a project's and a draft's (R12): a project's from 420 px, in pixels, a
 * draft's from half the window, a share of it that another window's width is taken of, the one apart
 * from the other; the page to its left gives and takes what the panel does, and a drag across the
 * panel's text selects none of it. Its bounds and its keys are panel-divider.browser.test.tsx's, and
 * that both widths outlive a reload tests/projects/panel.spec.ts's.
 */

import { useState } from 'react';
import { expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { DraftEmpty } from '@/components/panel/draft-tab';
import { PanelFrame, ScrollingBody } from '@/components/panel/panel';
import { PanelDivider } from '@/components/panel/panel-divider';
import { ProjectFrame } from '@/components/projects/project-frame';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { InProject } from '@/testing/on-timeline';

/** The project list's width off a phone (F175.7). */
const LIST = 300;

function Page({ draft }: { draft: boolean }) {
  const [frame, setFrame] = useState<HTMLElement | null>(null);
  return (
    <InProject>
      <div className="flex h-window flex-col" style={{ marginLeft: LIST }}>
        <ProjectFrame
          ref={setFrame}
          head={null}
          side={
            <>
              <PanelDivider project={frame} draft={draft} />
              <PanelFrame draft={draft} tab={draft ? 'draft' : 'chat'} count={0} dot={null} head={null} onTab={() => undefined}>
                <ScrollingBody>
                  <DraftEmpty />
                </ScrollingBody>
              </PanelFrame>
            </>
          }
        >
          <div className="flex-1" data-testid="beside" />
        </ProjectFrame>
      </div>
    </InProject>
  );
}

test('a project’s is dragged from 420 px, a draft’s from half the window, a share of it on another; each is kept apart from the other, the page beside it, and a drag across the panel’s text selects none', async () => {
  await page.viewport(1600, 800);
  const screen = await mount(<Page draft={false} />);
  const [divider, panel, beside, text] = ['panel.divider', 'panel', 'beside', 'panel.draft.empty'].map((testId) => screen.getByTestId(testId));
  /** That the divider says `width`, the panel is as wide, at the window's edge, and the page ends where it starts. */
  const stands = async (width: number, at = 1600) => {
    await expect.element(divider!).toHaveAttribute('aria-valuenow', String(width));
    await expect.poll(() => boxOf(panel!).width).toBeCloseTo(width, 0);
    expect(boxOf(panel!).right).toBeCloseTo(at, 0);
    expect(boxOf(beside!).right).toBeLessThanOrEqual(boxOf(panel!).left + 1);
    expect(boxOf(beside!).width).toBeCloseTo(at - LIST - width, 0);
  };
  /** Drags the divider `by` pixels, level with the panel's text. */
  const drag = async (by: number) => {
    const [line, words] = [boxOf(divider!), boxOf(text!)];
    const [x, y] = [line.left + line.width / 2, words.top + words.height / 2];
    await userEvent.pointer([
      { coords: { x, y }, keys: '[MouseLeft>]' },
      ...[1, 2, 3, 4].map((step) => ({ coords: { x: x + (by * step) / 4, y } })),
    ]);
    await userEvent.pointer('[/MouseLeft]');
  };
  await stands(420);
  await drag(-60);
  await stands(480);

  await screen.rerender(<Page draft />);
  await stands(800);
  await drag(200);
  await stands(600);
  expect(window.getSelection()!.toString()).toBe('');
  // Three eighths of the window, on another of 1240 px.
  await page.viewport(1240, 800);
  await stands(465, 1240);

  await screen.rerender(<Page draft={false} />);
  await stands(480, 1240);
  expect((JSON.parse(localStorage.getItem('pilot')!) as { panelWidths: object }).panelWidths).toEqual({ project: 480, draft: 0.375 });
});
