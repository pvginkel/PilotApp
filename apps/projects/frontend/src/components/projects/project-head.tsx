/**
 * A project's head (F2): its name, ticket and repo, linked (F2.1); auto pilot's switch, asking in
 * its dialog as it turns on while confirmations it would take are open (F4.2), its warning
 * triangle while work briefed under the other setting runs (F4.3), or the Finished chip
 * once finished (F2.6, F4.1); while the project is unattended, its icon (F151.1); the step button
 * and its plan (F2.2, F3); the members (F2.5); the plan's notes (F2.7); the project's menu (F2.4).
 * Right after its name stands the badge
 * of the time its running work still takes (F156.8), the one of its work items' the server picks,
 * whose alert's sentence names that work item. The side panel beside it is always
 * open, and nothing in the head toggles it (F2.3): the chat is its Chat tab, the documents and the
 * handbook its Documents tab. A draft, which has no handbook (F129.2), has in its head its name,
 * the Draft chip, the unattended icon, its members and its menu (F46.2); its Create project stands
 * at its definition chat's end (`create-project.tsx`). An archived project's reads as it was left, marked archived,
 * its switch not to be flipped (D012). A phone's head is `phone-head.tsx`'s.
 *
 * In a tight head its parts give way in one order: the repo, the name down to its floor, 250px or
 * its own width where it is narrower, the step's name down to its floor, then the members, folding
 * to the first avatars and a count; the badge, the ticket, the chips, auto pilot and the icons keep their size,
 * and the step button stands no wider than 350px. Where they still run past the head, it stands in
 * its two rows: the name and auto pilot, the name taking what its row leaves, then the unattended
 * icon, the step, the members and the icons.
 */

import { useCallback, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { Archive, Bot, Flag } from 'lucide-react';
import { Avatar, cssPx, onceSized, SizeObserver } from 'pilot-ui';
import { Autopilot } from '@/components/projects/autopilot';
import { NotesButton } from '@/components/projects/plan-notes';
import { StepButton } from '@/components/projects/plan-popover';
import { ProjectMenu } from '@/components/projects/project-menu';
import { EtaBadge } from '@/components/shared/eta-badge';
import { LinkedText } from '@/components/shared/linked-text';
import type { ProjectHead as Project } from '@/hooks/use-projects';

interface ProjectHeadProps {
  project: Project;
  ref?: (element: HTMLElement | null) => void;
}

export function ProjectHead({ project, ref }: ProjectHeadProps) {
  return <ProjectHeadFrame ref={ref} project={project} autopilot={<Autopilot project={project} />} menu={<ProjectMenu project={project} />} />;
}

interface ProjectHeadFrameProps extends ProjectHeadProps {
  /** Auto pilot's switch and its warning triangle, on a project neither a draft nor finished. */
  autopilot: ReactNode;
  /** The project's menu, the head's last part, by which it is measured (`useRows`). */
  menu: ReactNode;
}

/** The head's two rows, around the switch and the menu, which read and write for themselves. */
export function ProjectHeadFrame({ project, autopilot, menu, ref }: ProjectHeadFrameProps) {
  const draft = project.state === 'draft';
  const [head, setHead] = useState<HTMLElement | null>(null);
  useRows(head);
  const name = project.name ?? 'New project';
  const heading = useNameFloor(name);
  const own = useCallback(
    (element: HTMLElement | null) => {
      setHead(element);
      ref?.(element);
    },
    [ref],
  );
  return (
    <header ref={own} className="feed-head" data-testid="project.head">
      <div className="head-row">
        <h1 ref={heading} data-testid="project.name">
          <LinkedText text={name} />
        </h1>
        <HeadEta project={project} />
        {draft && (
          <span className="chip draft-chip" data-testid="project.draft">
            Draft
          </span>
        )}
        {project.archived && (
          <span className="chip archived-chip" data-testid="project.archived">
            <Archive className="icon" aria-hidden="true" />
            Archived
          </span>
        )}
        {project.ticket && (
          <span className="ticket mono" data-testid="project.ticket">
            <LinkedText text={project.ticket} />
          </span>
        )}
        {project.repo && (
          <span className="repo mono" data-testid="project.repo">
            <LinkedText text={project.repo} />
          </span>
        )}
        <div className="grow" />
        {project.state === 'finished' ? <FinishedChip /> : !draft && autopilot}
      </div>
      <div className="head-row">
        <Unattended project={project} />
        {!draft && <StepButton projectId={project.id} tasks={project.tasks} />}
        <Members members={project.members} />
        {!draft && <NotesButton projectId={project.id} notes={project.notes} />}
        {menu}
      </div>
    </header>
  );
}

/** The head's badge (F156.8): the estimate the head carries, its alert's sentence naming the work item it is of. */
export function HeadEta({ project }: { project: Project }) {
  const { estimate } = project;
  if (estimate === null) return null;
  // A head's read names one of its own running work; an estimate read since may name one started after it.
  const title = project.running_work.find((work) => work.id === estimate.item_id)?.title ?? null;
  return <EtaBadge estimate={estimate} title={title} testId="project.eta" />;
}

const UNATTENDED = 'Unattended: Pilot creates, finishes and archives this project itself';

/**
 * The unattended flag (F151.1) while it is on, in any state: an icon, never a switch. Nothing here
 * switches it on; the menu's Take the project over switches it off.
 */
export function Unattended({ project }: { project: Project }) {
  if (!project.unattended) return null;
  return (
    <span className="unattended" role="img" aria-label={UNATTENDED} title={UNATTENDED} data-testid="project.unattended">
      <Bot className="icon" aria-hidden="true" />
    </span>
  );
}

/** The Finished chip, in auto pilot's place (F2.6), on a phone its icon alone, its word the tooltip's and a screen reader's. */
export function FinishedChip({ phone = false }: { phone?: boolean }) {
  return (
    <span className="chip finished-chip" title={phone ? 'Finished' : undefined} data-testid="project.finished">
      <Flag className="icon" aria-hidden="true" />
      <span className="chip-label">Finished</span>
    </span>
  );
}

// `.avatar.sm` is 29px wide, and each avatar after the first overlaps the one before by 2px.
const AVATAR = 29;
const OVERLAP = 2;
const across = (avatars: number) => avatars * AVATAR - (avatars - 1) * OVERLAP;

/**
 * In the order they joined, overlapping by 2px. In a tight head they give way last, once the step's
 * name is at its floor: they fold to the first avatars and a "+N" count of the rest, its tooltip
 * naming them, one avatar at least showing.
 */
function Members({ members }: { members: Project['members'] }) {
  const [box, setBox] = useState<HTMLDivElement | null>(null);
  const room = useWidth(box);
  if (members.length === 0) return null;
  // The box is as wide as every avatar until the head takes width from it: the count goes by the
  // width the head leaves it, never by what it shows, so a fold never makes room to unfold.
  const all = across(members.length);
  const shown = room === null || room > all - 0.5 ? members.length : Math.max(1, Math.floor((room + 0.5 - AVATAR) / (AVATAR - OVERLAP)));
  const folded = members.slice(shown);
  return (
    <div
      ref={setBox}
      className="members"
      style={{ flexBasis: all, minWidth: Math.min(all, across(2)) }}
      role="group"
      aria-label="Members"
      data-testid="project.members"
    >
      {members.slice(0, shown).map((member) => (
        <Avatar key={member.handle} who={{ name: member.name, initials: member.initials, slot: member.avatar_slot }} size="sm" />
      ))}
      {folded.length > 0 && (
        <span
          className="avatar sm"
          role="img"
          title={folded.map((member) => member.name).join(', ')}
          aria-label={`${folded.length} more: ${folded.map((member) => member.name).join(', ')}`}
          data-testid="project.members.more"
        >
          +{folded.length}
        </span>
      )}
    </div>
  );
}

// The least width the name gives way to in a tight head's one row, where it is wider.
const NAME_FLOOR = 250;

/**
 * Sets the name's floor, `--name-floor` (project-head.css), from the name measured whole: no CSS
 * width is the lesser of a length and the content's. Its width keeps its fraction, which
 * `scrollWidth` rounds away, and is rounded up, so that a name held at its own width is never cut. A name
 * that comes in a page that is hidden is measured as the page is shown.
 */
function useNameFloor(name: string) {
  const heading = useRef<HTMLHeadingElement>(null);
  useLayoutEffect(() => {
    const element = heading.current!;
    return onceSized(element, () => {
      element.style.removeProperty('--name-floor');
      // Its content's width, unpressed, read before the browser paints it so.
      element.style.flex = 'none';
      element.style.width = 'max-content';
      const whole = Math.ceil(cssPx(element.getBoundingClientRect().width));
      element.style.removeProperty('flex');
      element.style.removeProperty('width');
      element.style.setProperty('--name-floor', `${Math.min(NAME_FLOOR, whole)}px`);
    });
  }, [name]);
  return heading;
}

/**
 * Stands the head in its two rows while its last part, the menu, runs past it in one: measured in one
 * row whenever the head's width or its parts change, and where the head has no size, in a page that is
 * hidden, as that is shown.
 */
function useRows(head: HTMLElement | null): void {
  useLayoutEffect(() => {
    if (head === null) return;
    // React writes `className` only when it changes, so the class set here stays.
    const fit = () => {
      head.classList.remove('two-rows');
      const menu = head.querySelector(':scope > .head-row:last-child > :last-child')!;
      head.classList.toggle('two-rows', menu.getBoundingClientRect().right > head.getBoundingClientRect().right);
    };
    // The parent's width is the head's, and its height stays as the head stacks: an observer of the
    // head would be told, within the frame, of the height it just changed.
    const resized = new SizeObserver(fit);
    resized.observe(head.parentElement!);
    // As the page is shown, it is measured after the name's and the step's least widths, which wait for
    // that too.
    let letGo = () => {};
    const changed = new MutationObserver(() => {
      letGo();
      letGo = onceSized(head, fit);
    });
    changed.observe(head, { childList: true, subtree: true, characterData: true });
    return () => {
      letGo();
      resized.disconnect();
      changed.disconnect();
    };
  }, [head]);
}

/** The element's width, as the window and its neighbours change it, and the last it had in a page that is hidden; null until it is first measured. */
function useWidth(element: HTMLElement | null): number | null {
  const [width, setWidth] = useState<number | null>(null);
  useLayoutEffect(() => {
    if (element === null) return;
    // The observer reports the width when it starts, and again on every change.
    const observer = new SizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(element);
    return () => observer.disconnect();
  }, [element]);
  return width;
}
