/**
 * A project's head whole, off a phone and on one, as the app composes it (F2): auto pilot's switch or
 * the menu's row, the warning triangle's place and the project's menu in their slots, with the
 * shell's keys beside them. What they write is the test's own calls, and every other one is refused
 * with a `console.error` that names it, which fails the test.
 */

import type { ReactNode } from 'react';
import { AutopilotSwitch } from '@/components/projects/autopilot';
import { PhoneHeadFrame } from '@/components/projects/phone-head';
import { ProjectHeadFrame } from '@/components/projects/project-head';
import { StandingMenu } from '@/components/projects/project-menu';
import { HomeArrow } from '@/components/shell/home-head';
import { useFlipPress } from '@/hooks/use-autopilot-flip';
import type { ProjectHead } from '@/hooks/use-projects';
import { InProject } from '@/testing/on-timeline';
import { ShellKeys } from '@/testing/shell-keys';

interface HeadWrites {
  onFlip: Parameters<typeof useFlipPress>[1];
  onJoin: () => Promise<unknown>;
  onLeave: () => Promise<unknown>;
  onTransition: Parameters<typeof StandingMenu>[0]['onTransition'];
}

const unexpected = (name: keyof HeadWrites) => (): Promise<never> => {
  console.error(`The test gave no write \`${name}\``);
  return Promise.reject(new Error(name));
};

const headWrites = (over: Partial<HeadWrites>): HeadWrites => ({
  onFlip: unexpected('onFlip'),
  onJoin: unexpected('onJoin'),
  onLeave: unexpected('onLeave'),
  onTransition: unexpected('onTransition'),
  ...over,
});

interface WholeHeadProps extends Partial<HeadWrites> {
  project: ProjectHead;
  /** Auto pilot's warning triangle, none unless given. */
  warning?: ReactNode;
  /** Discuss on the project's screens, which does nothing unless given. */
  discuss?: (link: string) => void;
  /** What stands under the head. */
  children?: ReactNode;
}

interface DeskHeadProps extends WholeHeadProps {
  /** The page's width beside the side panel, in its pixels; and its height, which a head that takes a second row leaves as it is. */
  width: number;
  height?: number;
}

/** The head off a phone, on a page of the width given: the window is to be wider than that. */
export function WholeProjectHead({ project, width, height = 300, warning = null, discuss, children, ...over }: DeskHeadProps) {
  const { onFlip, onJoin, onLeave, onTransition } = headWrites(over);
  const flip = useFlipPress(project, onFlip);
  return (
    <InProject discuss={discuss} archived={project.archived} autopilotOff={!project.autopilot}>
      <ShellKeys />
      <div className="project-main" style={{ width, height, flex: 'none' }}>
        <ProjectHeadFrame
          project={project}
          autopilot={<AutopilotSwitch flip={flip} archived={project.archived} warning={warning} />}
          menu={<StandingMenu project={project} onJoin={onJoin} onLeave={onLeave} onTransition={onTransition} />}
        />
        {children}
      </div>
    </InProject>
  );
}

interface PhoneHeadProps extends WholeHeadProps {
  onHome?: () => void;
  onPlan?: () => void;
}

const nothing = () => undefined;

/** The head on a phone, whose menu has auto pilot's row: the window is to be a phone's. */
export function WholePhoneHead({ project, warning = null, discuss, onHome = nothing, onPlan = nothing, children, ...over }: PhoneHeadProps) {
  const { onFlip, onJoin, onLeave, onTransition } = headWrites(over);
  const flip = useFlipPress(project, onFlip);
  return (
    <InProject discuss={discuss} archived={project.archived} autopilotOff={!project.autopilot}>
      <ShellKeys />
      <div className="project-main h-window">
        <PhoneHeadFrame
          project={project}
          home={<HomeArrow tinted={false} onHome={onHome} />}
          warning={warning}
          menu={<StandingMenu project={project} autopilot={flip} onJoin={onJoin} onLeave={onLeave} onTransition={onTransition} />}
          onPlan={onPlan}
        />
        {children}
      </div>
    </InProject>
  );
}
