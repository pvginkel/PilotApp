/**
 * A project's tab (F1.1, F1.2): a flat row, its name on one line, cut with an ellipsis, the whole
 * name its tooltip, and under it its status line, a step smaller, at most two lines; it names no
 * ticket. It opens the project at its own address, which off a phone moves on to the tab it was
 * left on (F1.6). Its status icon before its name, the pause (F1.3, F141); at the name line's end
 * the badge counting the items waiting on the person, orange when one of them is urgent, and a blue
 * ring while the only one it counts is folded on the timeline (F1.4, F12.3), then the plan's donut, none on a draft or on a plan with no steps, the badge first so that the
 * donut keeps its place as the badge comes and goes (the mockup's "The plan's donut on a project's
 * tile"). It stands on Chat's list's grid (F175.7; projects.css). The tab of the project on screen,
 * at its own address or an item's under it, is the current page's, and it takes the place of the
 * browser's entry, as every move within a project does (F97). On a phone, a row of the home's
 * (F98.6), it opens the project over the home, on its Timeline. An <a> itself, its repos and
 * environments link through spans (F91, F93), and its ticket ids are plain text, so that a tap on
 * the tab never opens the tracker. Under the mouse or a finger it reads what its project's screen
 * shows first (`screen-reads.ts`).
 */

import type { ReactNode } from 'react';
import { Link } from '@tanstack/react-router';
import { StatusIcon } from '@/components/projects/status-icon';
import { LinkedText } from '@/components/shared/linked-text';
import { StepRing } from '@/components/shared/steps-button';
import { Time } from '@/components/shared/time';
import { usePhone } from '@/hooks/use-phone';
import { OVER_HOME } from '@/hooks/use-phone-home';
import { useProjectOnScreen } from '@/hooks/use-project-address';
import { isRing, shownName, type ProjectTab as Project } from '@/hooks/use-projects';
import { projectStatusLine } from '@/lib/utils/status-labels';
import { cn } from '@/lib/utils';

export function ProjectTab({ project, archived = false }: { project: Project; archived?: boolean }) {
  const onScreen = useProjectOnScreen() === project.id;
  return <ProjectTile project={project} onScreen={onScreen} icon={<StatusIcon project={project} archived={archived} />} />;
}

interface ProjectTileProps {
  project: Project;
  /** The project is the one on screen. */
  onScreen: boolean;
  /** Its status icon, which writes the pause. */
  icon: ReactNode;
}

/** The tab itself, around its status icon. */
export function ProjectTile({ project, onScreen, icon }: ProjectTileProps) {
  const status = projectStatusLine(project);
  const phone = usePhone();
  const name = shownName(project);
  const { badge, progress } = project;
  const ring = project.state !== 'draft' && progress.total > 0;
  const ringed = isRing(badge);
  return (
    <Link
      to="/projects/$address"
      params={{ address: project.address }}
      // The tab of the project on screen is no switch (F1.6): it goes to the project's own address.
      state={phone ? OVER_HOME : onScreen ? undefined : { fromList: project.id }}
      replace={onScreen}
      preload="intent"
      className={cn('tab', project.state === 'finished' && 'finished', project.state === 'draft' && 'draft-tab')}
      data-testid="projects.tab"
    >
      <div className="tab-name">
        {icon}
        <span className="tab-title" title={name} data-testid="projects.tab.name">
          <LinkedText text={name} nested tickets={false} />
        </span>
        {(badge.count > 0 || ring) && (
          <span className="tab-marks" data-testid="projects.tab.marks">
            {badge.count > 0 && (
              <span
                className={cn('count-badge', ringed ? 'ringed' : badge.urgent && 'urgent')}
                title={`${badge.count} waiting on you`}
                data-testid="projects.tab.badge"
                data-urgent={badge.urgent}
                data-ring={ringed}
              >
                {badge.count}
              </span>
            )}
            {ring && <StepRing done={progress.done} now={progress.in_progress.length} total={progress.total} testId="projects.tab.ring" />}
          </span>
        )}
      </div>
      <div className="tab-status" data-testid="projects.tab.status">
        <span className="tab-step" title={status.text} data-testid="projects.tab.step">
          <LinkedText text={status.text} nested tickets={false} />
          {status.at && (
            <>
              {' '}
              <Time at={status.at} />
            </>
          )}
        </span>
      </div>
    </Link>
  );
}
