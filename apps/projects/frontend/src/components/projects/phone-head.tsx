/**
 * A project's head on a phone (F2.8, F98.3), one line: the arrow to the home; the name and its chip,
 * with no ticket and no repo; after the name the badge of the time its running work still takes,
 * its alert's sentence spanning the page under the head (F156.8); auto pilot's warning triangle while
 * it shows, a tap on it saying its words (F4.3), or the Finished chip in its place, the Archived and
 * Finished chips their icon alone, their word the tooltip's and a screen reader's; while the project
 * is unattended, its icon (F151.1); the plan's donut alone, a tap on it showing the Plan tab (F3.7);
 * the members, two circles at most (F2.5); the plan's notes button while it shows (F2.7); the
 * project's menu (F2.4), auto pilot's switch its first row (F4.5). A draft's has its
 * name, the Draft chip, the unattended icon, its members and its menu. The
 * project's chat and documents, and a draft's Draft, are tabs at the bottom (`phone-project.tsx`),
 * the Documents tab listing the handbook. A tight head gives way in the name alone, cut to nothing
 * (D073).
 */

import type { ReactNode } from 'react';
import { Archive } from 'lucide-react';
import { BriefedOtherwise } from '@/components/projects/autopilot';
import { PlanDonut } from '@/components/projects/plan-popover';
import { NotesButton } from '@/components/projects/plan-notes';
import { FinishedChip, HeadEta, Unattended } from '@/components/projects/project-head';
import { ProjectMenu } from '@/components/projects/project-menu';
import { Avatar } from '@/components/shared/avatar';
import { LinkedText } from '@/components/shared/linked-text';
import { HomeButton } from '@/components/shell/home-head';
import { useAutopilotFlip } from '@/hooks/use-autopilot-flip';
import type { ProjectHead as Project } from '@/hooks/use-projects';

interface PhoneHeadProps {
  project: Project;
  /** Shows the home. */
  onHome: () => void;
  /** Shows the Plan tab. */
  onPlan: () => void;
}

export function PhoneHead({ project, onHome, onPlan }: PhoneHeadProps) {
  const autopilot = useAutopilotFlip(project);
  return (
    <PhoneHeadFrame
      project={project}
      home={<HomeButton onHome={onHome} />}
      warning={<BriefedOtherwise project={project} phone />}
      menu={<ProjectMenu project={project} autopilot={autopilot} />}
      onPlan={onPlan}
    />
  );
}

interface PhoneHeadFrameProps extends Pick<PhoneHeadProps, 'project' | 'onPlan'> {
  /** The arrow to the home. */
  home: ReactNode;
  /** Auto pilot's warning triangle, on a project neither a draft nor finished. */
  warning: ReactNode;
  /** The project's menu. */
  menu: ReactNode;
}

/** The head's one line, around the arrow, the triangle and the menu, which read and write for themselves. */
export function PhoneHeadFrame({ project, home, warning, menu, onPlan }: PhoneHeadFrameProps) {
  const draft = project.state === 'draft';
  return (
    <header className="feed-head phone-head" data-testid="project.head">
      {home}
      <h1 data-testid="project.name">
        <LinkedText text={project.name ?? 'New project'} />
      </h1>
      <HeadEta project={project} />
      {draft && (
        <span className="chip draft-chip" data-testid="project.draft">
          Draft
        </span>
      )}
      {project.archived && (
        <span className="chip archived-chip" title="Archived" data-testid="project.archived">
          <Archive className="icon" aria-hidden="true" />
          <span className="chip-label">Archived</span>
        </span>
      )}
      <div className="grow" />
      {project.state === 'finished' ? <FinishedChip phone /> : !draft && warning}
      <Unattended project={project} />
      {!draft && <PlanDonut tasks={project.tasks} onShow={onPlan} />}
      <Members members={project.members} />
      {!draft && <NotesButton projectId={project.id} notes={project.notes} />}
      {menu}
    </header>
  );
}

/**
 * Two circles at most, overlapping by 2px: the first member's avatar, then the second's where there
 * are two, or a "+N" for the rest where there are more, its tooltip naming them.
 */
function Members({ members }: { members: Project['members'] }) {
  if (members.length === 0) return null;
  const shown = members.length > 2 ? members.slice(0, 1) : members;
  const rest = members.slice(shown.length);
  const names = rest.map((member) => member.name).join(', ');
  return (
    <div className="members" role="group" aria-label="Members" data-testid="project.members">
      {shown.map((member) => (
        <Avatar key={member.handle} who={{ name: member.name, initials: member.initials, slot: member.avatar_slot }} size="sm" />
      ))}
      {rest.length > 0 && (
        <span className="avatar sm rest" role="img" title={names} aria-label={`${rest.length} more: ${names}`} data-testid="project.members.more">
          +{rest.length}
        </span>
      )}
    </div>
  );
}
