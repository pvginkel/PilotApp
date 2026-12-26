/**
 * A project's status as one icon on its tab, before the project's name (F1.3, F141.1), the running
 * glyph the mockup's live dot, pulsing; and the pause (F141.2). A click, a key, or a tap on the
 * phone asks first, in the app's one question under the icon (F67.1; ask.tsx): Pause for a project
 * that is not paused, the pause glyph showing under the pointer, and Resume for one paused or
 * pausing, the play glyph showing there, each in the primary with its glyph and no mark of Pilot's
 * work (F59.3); while it asks, the icon holds that glyph on its hover's tint. The act is a press
 * that writes, one at a time across the app (use-press.ts), its spinner in the question until the
 * list is read again, the question dropped then, the focus back on the icon. On any touch screen a
 * tap acts only where its own point lies inside the icon: Chromium hands the icon a tap from a few
 * pixels beside it too, and that one opens the project, as a tap on the tile does. An archived
 * project's icon shows its status alone, since the record refuses its pause and its resume (D012).
 * `StatusIcon` writes the act, and `StatusMark` is the icon itself.
 */

import { useRef, type KeyboardEvent, type MouseEvent, type PointerEvent, type SyntheticEvent } from 'react';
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

/** What a press asks for: the pause, or the resume. */
type Turn = 'paused' | 'resumed';

interface StatusIconProps {
  project: Project;
  archived: boolean;
}

export function StatusIcon({ project, archived }: StatusIconProps) {
  // The write stays pending until every query is read again, the list included.
  const transition = usePostProjectsTransitionsByProjectId(UNTIL_READ);
  const turn = (kind: Turn) => {
    const fields = { project: project.id, kind };
    trackFormSubmit(PAUSE_FORM, fields);
    return transition.mutateAsync({ path: { project_id: project.id }, body: { kind } }).then(
      () => trackFormSuccess(PAUSE_FORM, fields),
      (error: unknown) => {
        trackFormError(PAUSE_FORM, fields);
        throw error;
      },
    );
  };
  // The hook writes nothing but what `turn` gives it.
  const asked = transition.isPending ? (transition.variables.body.kind as Turn) : null;
  return <StatusMark project={project} archived={archived} asked={asked} onTurn={turn} />;
}

interface StatusMarkProps extends StatusIconProps {
  /** The act on its way, until the list is read again; null while none is. */
  asked: Turn | null;
  /** Pauses the project or resumes it; its promise is refused where the record refuses it, which the query client has toasted by then. */
  onTurn: (kind: Turn) => Promise<void>;
}

/** The icon and its question; none on a project with no status, a draft or a finished one. */
export function StatusMark({ project, archived, asked, onTurn }: StatusMarkProps) {
  const press = usePress();
  const ask = useAsk<HTMLSpanElement>();
  const { anchor, drop } = ask;
  // Whether the last press the icon was handed had its own point beside it.
  const beside = useRef(false);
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

  // What a press asks: the act on its way, else the one the status offers.
  const kind: Turn = asked ?? (status === 'paused' || status === 'pausing' ? 'resumed' : 'paused');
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
  // The click of a tap handed over from beside the icon has its point moved inside it; the press
  // before it keeps the tap's own.
  const onPointerDown = (event: PointerEvent) => {
    beside.current = !holds(event.currentTarget, event);
  };
  const onClick = (event: MouseEvent<HTMLElement, globalThis.PointerEvent>) => {
    if (event.nativeEvent.pointerType === 'touch' && beside.current) return;
    open(event);
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'Enter' || event.key === ' ') open(event);
  };
  const act = () => {
    press.run(() => onTurn(kind).then(drop, () => undefined));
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
        onPointerDown={onPointerDown}
        onClick={onClick}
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
        pending={press.held !== null || asked !== null}
        onAct={act}
        testId="projects.tab.pause-ask"
      />
    </>
  );
}

/** Whether the pointer's point lies in the element's box, both in the window's pixels. */
function holds(element: Element, { clientX, clientY }: PointerEvent): boolean {
  const box = element.getBoundingClientRect();
  return clientX >= box.left && clientX < box.right && clientY >= box.top && clientY < box.bottom;
}

/** One glyph of the icon: the one at rest, or the one under the pointer and the focus, and while it asks. */
function Glyph({ icon: Icon, at, name }: { icon: LucideIcon; at: 'rest' | 'hover'; name: string }) {
  return (
    <span className={`glyph-${at}`} data-testid={`projects.tab.status-icon.${at}`} data-glyph={name}>
      <Icon className="icon" aria-hidden="true" />
    </span>
  );
}
