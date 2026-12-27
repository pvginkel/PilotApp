/**
 * A project's page off a phone, its layout alone (panel.css), a project's, a draft's or a new
 * project's (`$address.tsx`, `new-project.tsx`): the head over the tab line and the stage, where the
 * timeline or a draft's definition chat stands, or the tab showing in its place; beside them the
 * divider and the side panel.
 */

import type { ReactNode, Ref } from 'react';

interface ProjectFrameProps {
  /** The page, which the divider sets the panel's width on. */
  ref: Ref<HTMLDivElement>;
  head: ReactNode;
  /** The tab line, none on a new project. */
  tabs?: ReactNode;
  /** The divider and the side panel. */
  side: ReactNode;
  /** What the stage holds. */
  children: ReactNode;
}

export function ProjectFrame({ ref, head, tabs, side, children }: ProjectFrameProps) {
  return (
    <div ref={ref} className="project">
      <div className="project-main">
        {head}
        {tabs}
        <div className="stage">{children}</div>
      </div>
      {side}
    </div>
  );
}
