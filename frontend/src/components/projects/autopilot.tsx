/**
 * Auto pilot on a project (F4): its switch, off a phone in the head and on a phone the project
 * menu's first row (F4.5), the two pressing one flip (`use-autopilot-flip.ts`); and its warning
 * triangle, beside the switch in the head, and on a phone alone in the head where the switch would
 * stand (F2.8).
 */

import type { ReactNode } from 'react';
import { TriangleAlert } from 'lucide-react';
import { AutopilotDialog } from '@/components/projects/autopilot-dialog';
import { AutopilotIcon } from '@/components/shared/autopilot-icon';
import { MenuSwitch } from '@/components/shared/menu';
import { Popover } from '@/components/shared/popover';
import { useAutopilotFlip, type AutopilotFlip } from '@/hooks/use-autopilot-flip';
import type { ProjectHead as Project } from '@/hooks/use-projects';
import type { TimelineItem } from '@/hooks/use-timeline';
import { STOPPABLE } from '@/hooks/use-work-acts';
import { useGetProjectsTimelineByProjectId } from '@/lib/api/generated/hooks';

const HANDS_OVER = 'Auto pilot hands the project to Pilot; it still asks on the held column';

/** The head's switch, its flips written and its triangle's items read here. */
export function Autopilot({ project }: { project: Project }) {
  const flip = useAutopilotFlip(project);
  return <AutopilotSwitch flip={flip} archived={project.archived} warning={<BriefedOtherwise project={project} />} />;
}

interface AutopilotSwitchProps {
  flip: AutopilotFlip;
  /** The project is archived: the switch is not to be flipped. */
  archived: boolean;
  /** The warning triangle. */
  warning: ReactNode;
}

/** The switch itself, its triangle after it, and the dialog it asks in. */
export function AutopilotSwitch({ flip, archived, warning }: AutopilotSwitchProps) {
  return (
    <>
      <button
        type="button"
        className="switch"
        role="switch"
        aria-checked={flip.on}
        aria-disabled={flip.pending || undefined}
        disabled={archived}
        title={HANDS_OVER}
        onClick={flip.toggle}
        data-testid="project.autopilot"
      >
        <span className="track">
          <span className="knob" />
        </span>
        Auto pilot
      </button>
      {warning}
      {flip.question && <AutopilotDialog question={flip.question} />}
    </>
  );
}

/**
 * The switch as a row of the project's menu, which stays open as it turns. Where the press asks
 * first, the menu closes under the dialog, which the menu's holder draws: a closed menu holds nothing.
 */
export function AutopilotRow({ flip }: { flip: AutopilotFlip }) {
  return (
    <MenuSwitch
      icon={<AutopilotIcon />}
      on={flip.on}
      pending={flip.pending}
      title={HANDS_OVER}
      onPress={(close) => {
        if (flip.asksFirst) close();
        flip.toggle();
      }}
      testId="project.menu.autopilot"
    >
      Auto pilot
    </MenuSwitch>
  );
}

const BRIEFED_OTHERWISE = 'The change applies to work started from now on: a running session keeps the grants it was briefed with';

/** The warning triangle, over the project's items as its timeline reads them. */
export function BriefedOtherwise({ project, phone }: { project: Project; phone?: boolean }) {
  const { data } = useGetProjectsTimelineByProjectId({ path: { project_id: project.id } });
  return <SwitchWarning items={data?.items ?? []} autopilot={project.autopilot} phone={phone} />;
}

interface SwitchWarningProps {
  /** The project's items; none until they are read. */
  items: readonly TimelineItem[];
  /** How the switch stands. */
  autopilot: boolean;
  phone?: boolean;
}

/**
 * The warning triangle while one of the work `items` runs, starts or waits at the gate that its
 * start briefed under the switch's other setting (F4.3). Its words are its tooltip, and on a phone,
 * which hovers nothing, a tap on it shows them in a popover under it.
 */
export function SwitchWarning({ items, autopilot, phone = false }: SwitchWarningProps) {
  const otherwise = items.some(({ work }) => work !== null && STOPPABLE.includes(work.state) && work.autopilot !== autopilot);
  if (!otherwise) return null;
  if (!phone) {
    return (
      <span className="switch-warning" role="img" aria-label={BRIEFED_OTHERWISE} title={BRIEFED_OTHERWISE} data-testid="project.autopilot.warning">
        <TriangleAlert className="icon" aria-hidden="true" />
      </span>
    );
  }
  return (
    <Popover
      label={BRIEFED_OTHERWISE}
      anchorClassName="head-icon"
      className="warning-pop"
      testId="project.autopilot.warning.popover"
      trigger={({ open, toggle }) => (
        <button
          type="button"
          className="btn btn-ghost btn-sm btn-icon warning-button"
          title={BRIEFED_OTHERWISE}
          aria-label={BRIEFED_OTHERWISE}
          aria-haspopup="dialog"
          aria-expanded={open}
          onClick={toggle}
          data-testid="project.autopilot.warning"
        >
          <TriangleAlert className="icon" aria-hidden="true" />
        </button>
      )}
    >
      {BRIEFED_OTHERWISE}
    </Popover>
  );
}
