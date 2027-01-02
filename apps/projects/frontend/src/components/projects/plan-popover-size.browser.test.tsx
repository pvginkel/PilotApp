/**
 * The plan's popover on a project's page (F3.8), beside the lists and the side panel as the page lays
 * them out: 400 px wide, its steps 5 px apart, under its button and inside the window at every width
 * off a phone, the head in one row and in two, though it is wider than what stands left of its button.
 * A run's popover is steps-button.browser.test.tsx's.
 */

import { useState } from 'react';
import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { PanelFrame } from '@/components/panel/panel';
import { PanelDivider } from '@/components/panel/panel-divider';
import { AutopilotSwitch } from '@/components/projects/autopilot';
import { ProjectFrame } from '@/components/projects/project-frame';
import { ProjectHeadFrame } from '@/components/projects/project-head';
import { StandingMenu } from '@/components/projects/project-menu';
import { DeskBody } from '@/components/shell/desk-frame';
import { DrawerButton } from '@/components/shell/drawer';
import { WindowFrame } from '@/components/shell/window-frame';
import { useFlipPress } from '@/hooks/use-autopilot-flip';
import { usePageListWidth } from '@/hooks/use-list-width';
import { useNarrow } from '@/hooks/use-narrow';
import type { ProjectHead } from '@/hooks/use-projects';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { ADA, BEN, InProject } from '@/testing/on-timeline';
import { planNote, planTask } from '@/testing/plan';
import { projectHead } from '@/testing/project';

const none = () => Promise.reject(new Error('Something was written'));
const nothing = () => undefined;

/** The app off a phone with a project open: the lists, a closed drawer with its button at the narrow width, and the project's page, its side panel on the Chat tab. */
function Desk({ project }: { project: ProjectHead }) {
  const [own, setOwn] = useState<HTMLElement | null>(null);
  const [head, setHead] = useState<HTMLElement | null>(null);
  const flip = useFlipPress(project, none);
  const drawer = useNarrow() ? { open: false, toggle: nothing, close: nothing } : null;
  usePageListWidth();
  return (
    <InProject>
      <WindowFrame>
        <div className="screen-stack">
          <DeskBody away={false} inView drawer={drawer} toggle={drawer && <DrawerButton drawer={drawer} tinted={false} />} list={null}>
            <ProjectFrame
              ref={setOwn}
              head={
                <ProjectHeadFrame
                  ref={setHead}
                  project={project}
                  autopilot={<AutopilotSwitch flip={flip} archived={false} warning={null} />}
                  menu={<StandingMenu project={project} onJoin={none} onLeave={none} onTransition={none} />}
                />
              }
              side={
                <>
                  <PanelDivider project={own} draft={false} />
                  <PanelFrame draft={false} tab="chat" count={0} dot={null} head={head} onTab={nothing}>
                    {null}
                  </PanelFrame>
                </>
              }
            >
              {null}
            </ProjectFrame>
          </DeskBody>
        </div>
      </WindowFrame>
    </InProject>
  );
}

// A short head keeps one row at every width; a long one takes two where it is tight.
test.each<{ what: string; over: Partial<ProjectHead>; rows: string[] }>([
  { what: 'one row', over: { name: 'Go', tasks: [planTask('d', 'pending')] }, rows: ['one'] },
  {
    what: 'one row and in two',
    over: {
      name: 'Tight-camping has a long name that runs on past its row',
      ticket: 'PL-7',
      members: [ADA, BEN].map(({ handle, name, initials, avatar_slot }) => ({ handle, name, initials, avatar_slot: avatar_slot! })),
      tasks: [
        planTask('a', 'done'),
        planTask('b', 'in_progress', { notes: [planNote('first'), planNote('second')] }),
        planTask('c', 'pending', { notes: [planNote('third')] }),
        planTask('d', 'pending'),
      ],
    },
    rows: ['one', 'two'],
  },
])('The plan’s popover is 400 px wide, its steps 5 px apart, inside the window at every width off a phone, its head in $what', async ({ over, rows }) => {
  const seen = new Set<string>();
  for (const width of [744, 800, 900, 1024, 1199, 1200, 1280, 1920]) {
    await page.viewport(width, 720);
    const screen = await mount(<Desk project={projectHead(over)} />);
    const step = screen.getByTestId('project.step');
    await step.click();
    const [plan, button] = [screen.getByTestId('project.plan'), step].map(boxOf);
    expect(plan!.width, `at ${width}`).toBe(400);
    // Under its button, the whole of it.
    expect(plan!.left, `at ${width}`).toBeLessThanOrEqual(button!.left + 0.5);
    expect(plan!.right, `at ${width}`).toBeGreaterThanOrEqual(button!.right - 0.5);
    expect(plan!.left, `at ${width}`).toBeGreaterThanOrEqual(0);
    expect(plan!.right, `at ${width}`).toBeLessThanOrEqual(width);
    seen.add(screen.getByTestId('project.head').element().classList.contains('two-rows') ? 'two' : 'one');
    const first = getComputedStyle(screen.getByTestId('project.plan.step').nth(0).element());
    expect([first.paddingTop, first.paddingBottom]).toEqual(['5px', '5px']);
    await screen.unmount();
  }
  expect([...seen].sort()).toEqual(rows);
});
