/**
 * A project's status as one icon on its tab, before the project's name (F1.3, F141.1), the running
 * glyph the mockup's live dot, pulsing; and the pause (F141.2). A click, a key, or a tap on the
 * phone asks first, in the app's one question under the icon (F67.1; ask.tsx): Pause for a project
 * that is not paused, the pause glyph showing under the pointer, and Resume for one paused or
 * pausing, the play glyph showing there, each in the primary with its glyph and no mark of Pilot's
 * work (F59.3); while it asks, the icon holds that glyph on its hover's tint. The act is a press
 * that writes, one at a time across the app (use-press.ts), its spinner in the question until the
 * list is read again, the question dropped then, the focus back on the icon. An archived project's
 * icon shows its status alone, since the record refuses its pause and its resume (D012).
 */

import type { KeyboardEvent, SyntheticEvent } from 'react';
import { Pause, Play, type LucideIcon } from 'lucide-react';
import { AskPop } from '@/components/shared/ask';
import { useAsk } from '@/hooks/use-ask';
import { usePress } from '@/hooks/use-press';
import type { ProjectTab as Project } from '@/hooks/use-projects';
import { usePostProjectsTransitionsByProjectId } from '@/lib/api/generated/hooks';
import { UNTIL_READ } from '@/lib/api/until-read';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';
import { cn } from '@/lib/utils';
import { projectStatusIcon } from '@/lib/utils/status-labels';

const PAUSE_FORM = 'projects.tab.pause';

interface StatusIconProps {
  project: Project;
  archived: boolean;
}

export function StatusIcon({ project, archived }: StatusIconProps) {
  // The write stays pending until every query is read again, the list included.
  const transition = usePostProjectsTransitionsByProjectId(UNTIL_READ);
  const press = usePress();
  const ask = useAsk<HTMLSpanElement>();
  const { anchor, drop } = ask;
  const status = project.status;
  if (status === null) return null;
  const { label, icon } = projectStatusIcon(status);

  if (archived) {
    return (
      <span className="status-icon" role="img" aria-label={label} title={label} data-testid="projects.tab.status-icon" data-status={status}>
        <Glyph icon={icon} at="rest" name={status} />
      </span>
    );
  }

  const asked = transition.isPending ? transition.variables.body.kind : null;
  // What a press asks: the act on its way, else the one the status offers.
  const kind = asked ?? (status === 'paused' || status === 'pausing' ? 'resumed' : 'paused');
  const verb = kind === 'paused' ? 'Pause' : 'Resume';
  const glyph = kind === 'paused' ? Pause : Play;
  const what = `${label} · ${verb} the project`;
  const open = (event: SyntheticEvent) => {
    // The tab's link must not open the project too: the click bubbles to it, and so does Enter,
    // which a link turns into a click of its own.
    event.preventDefault();
    event.stopPropagation();
    ask.trigger.onClick();
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'Enter' || event.key === ' ') open(event);
  };
  const act = () => {
    press.run(() => {
      const fields = { project: project.id, kind };
      trackFormSubmit(PAUSE_FORM, fields);
      return transition.mutateAsync({ path: { project_id: project.id }, body: { kind } }).then(
        () => {
          trackFormSuccess(PAUSE_FORM, fields);
          drop();
        },
        () => trackFormError(PAUSE_FORM, fields),
      );
    });
  };
  return (
    <>
      {/* The tab is a link, where a button cannot nest: a span acts as one, as NestedLink does. */}
      <span
        ref={anchor}
        className={cn('status-icon', ask.open && 'asking')}
        role="button"
        tabIndex={0}
        aria-label={what}
        aria-busy={asked !== null}
        title={what}
        {...ask.trigger}
        onClick={open}
        onKeyDown={onKeyDown}
        data-testid="projects.tab.status-icon"
        data-status={status}
      >
        <Glyph icon={icon} at="rest" name={status} />
        <Glyph icon={glyph} at="hover" name={kind === 'paused' ? 'pause' : 'play'} />
      </span>
      <AskPop
        ask={ask}
        label={verb}
        icon={glyph}
        tone="primary"
        title={`${verb} the project`}
        pending={press.held !== null || transition.isPending}
        onAct={act}
        testId="projects.tab.pause-ask"
      />
    </>
  );
}

/** One glyph of the icon: the one at rest, or the one under the pointer and the focus, and while it asks. */
function Glyph({ icon: Icon, at, name }: { icon: LucideIcon; at: 'rest' | 'hover'; name: string }) {
  return (
    <span className={`glyph-${at}`} data-testid={`projects.tab.status-icon.${at}`} data-glyph={name}>
      <Icon className="icon" aria-hidden="true" />
    </span>
  );
}
