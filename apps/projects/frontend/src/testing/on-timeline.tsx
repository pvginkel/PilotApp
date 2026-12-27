/**
 * What a project's screens and the shell give its timeline, around the items a test draws there:
 * the project shown, who is signed in, its Discuss and its folds as the test's own calls, and the
 * column its styles are keyed on (timeline.css). Beside them stands the address the router is at,
 * which a press on a link or a line moves to.
 */

import type { ReactNode } from 'react';
import { useLocation } from '@tanstack/react-router';
import { FoldsContext, type useFolds } from '@/components/timeline/fold';
import { DiscussContext } from '@/hooks/use-discuss';
import { ShownProjectContext } from '@/hooks/use-project-address';
import { PersonProvider } from '@/hooks/use-self';
import type { TimelineUser } from '@/hooks/use-timeline';

/** The project shown. */
export const PROJECT_ID = '00000000-0000-4000-8000-0000000000a1';
const PROJECT = { id: PROJECT_ID, address: 'camping' };

/** Where the project's addresses start. */
export const AT_PROJECT = `/projects/${PROJECT.address}`;

/** The person signed in, and another member. */
export const ADA: TimelineUser = { kind: 'person', handle: 'ada', name: 'Ada Example', initials: 'AE', avatar_slot: 1 };
export const BEN: TimelineUser = { kind: 'person', handle: 'ben', name: 'Ben Example', initials: 'BE', avatar_slot: 2 };

const SELF = { handle: ADA.handle, handle_prefill: null, name: ADA.name, initials: ADA.initials, avatar_slot: 1, alarms: false, join_calls: false };

interface InProjectProps {
  discuss?: (link: string) => void;
  /** The project is archived; and its auto pilot is off. */
  archived?: boolean;
  autopilotOff?: boolean;
  children: ReactNode;
}

/** What a project's screens hand down to whatever they show. */
export function InProject({ discuss = () => undefined, archived = false, autopilotOff = false, children }: InProjectProps) {
  return (
    <ShownProjectContext value={{ ...PROJECT, archived, autopilotOff }}>
      <PersonProvider value={SELF}>
        <DiscussContext value={discuss}>
          {children}
          <Address />
        </DiscussContext>
      </PersonProvider>
    </ShownProjectContext>
  );
}

interface OnTimelineProps extends InProjectProps {
  folds?: ReturnType<typeof useFolds>;
}

export function OnTimeline({ folds = null, children, ...project }: OnTimelineProps) {
  return (
    <InProject {...project}>
      <FoldsContext value={folds}>
        <div className="feed" data-testid="timeline">
          <div className="feed-inner">{children}</div>
        </div>
      </FoldsContext>
    </InProject>
  );
}

/** The address the router is at, out of sight. */
function Address() {
  const { href } = useLocation();
  return (
    <output hidden data-testid="address">
      {href}
    </output>
  );
}
