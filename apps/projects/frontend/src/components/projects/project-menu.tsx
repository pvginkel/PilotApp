/**
 * The project's menu, at the end of its head (F2.4): Join or Leave, each at once with its toast
 * (F127); Finish or Reopen, Take the project over while it is unattended, and Archive, each asking
 * first in a dialog (F5.1, F6, F151.1, F128.1), Finish's and Archive's naming the running sessions
 * they stop; on an archived project only Bring back, which asks too (F128.3, D012). On a phone an
 * open project's opens with auto pilot's switch (F4.5), whose dialog it draws (F4.2). An adopted
 * project, which is never brought back and takes no member, has no menu (F152.8). What follows a
 * write, the toast or the dialog's closing, comes once the list and the head show the new standing.
 */

import { useRef, useState } from 'react';
import { Archive, ArchiveRestore, BotOff, Ellipsis, Flag, RotateCcw, UserMinus, UserPlus, type LucideIcon } from 'lucide-react';
import { AutopilotRow } from '@/components/projects/autopilot';
import { AutopilotDialog } from '@/components/projects/autopilot-dialog';
import { ConfirmDialog } from '@/components/shared/dialog';
import { LinkedText } from '@/components/shared/linked-text';
import { Menu, MenuItem } from '@/components/shared/menu';
import type { AutopilotFlip } from '@/hooks/use-autopilot-flip';
import { usePress } from '@/hooks/use-press';
import type { ProjectHead as Project } from '@/hooks/use-projects';
import { useToast } from '@/hooks/use-toast';
import {
  useDeleteProjectsMembershipByProjectId,
  usePostProjectsMembershipByProjectId,
  usePostProjectsTransitionsByProjectId,
} from '@/lib/api/generated/hooks';
import type { components } from '@/lib/api/generated/types';
import { UNTIL_READ } from '@/lib/api/until-read';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';

type Kind = components['schemas']['TransitionRequestSchema.e86ccd6']['kind'];
type Ask = 'finish' | 'reopen' | 'take-over' | 'archive' | 'bring-back';

interface Question {
  kind: Kind;
  /** The title is "<verb> <name>?", or "<verb> <name> <particle>?". */
  verb: string;
  particle?: string;
  lines: string[];
  note?: string;
  act: { label: string; icon: LucideIcon };
}

/** "A", "A and B", "A, B and C". */
const listOf = (names: string[]) => (names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`);

/** The work items whose sessions run, start or are held, which Finish and Archive stop, named; none when there are none. */
function runningLines(project: Project): string[] {
  // A work item always has its title.
  const names = project.running_work.map((work) => work.title!);
  if (names.length === 0) return [];
  return [names.length > 1 ? `${names.length} running sessions stop: ${listOf(names)}.` : `The running session stops: ${names[0]}.`];
}

// The texts are the operator's (D010), the running sessions' line the mockup's with each named
// (F5.1); none names the notifications, which a person assumes to work (D011).
function question(ask: Ask, project: Project): Question {
  switch (ask) {
    case 'finish': {
      const open = project.open_items;
      return {
        kind: 'finished',
        verb: 'Finish',
        lines: [
          ...runningLines(project),
          ...(open > 0 ? [`${open} open item${open > 1 ? 's close' : ' closes'} unanswered.`] : []),
          'Pilot starts nothing more, and auto pilot’s permissions end with the project.',
        ],
        note: 'The timeline and the chat stay, and the project can be reopened.',
        act: { label: 'Finish project', icon: Flag },
      };
    }
    case 'reopen':
      return {
        kind: 'reopened',
        verb: 'Reopen',
        lines: ['Pilot takes the plan up where it stood.', 'Auto pilot stays off until you turn it on.'],
        act: { label: 'Reopen project', icon: RotateCcw },
      };
    case 'take-over':
      return {
        kind: 'unattended_off',
        verb: 'Take',
        particle: 'over',
        lines: ['From now on you create, finish and archive it; Pilot no longer does.'],
        act: { label: 'Take it over', icon: BotOff },
      };
    case 'archive':
      return {
        kind: 'archived',
        verb: 'Archive',
        lines: [...runningLines(project), 'It leaves the project list for Archived, at the list’s foot.'],
        note: 'Nothing is deleted: Bring back returns it where it was.',
        act: { label: 'Archive project', icon: Archive },
      };
    case 'bring-back':
      return {
        kind: 'brought_back',
        verb: 'Bring back',
        lines: ['It returns to the project list, where it was.'],
        act: { label: 'Bring back', icon: ArchiveRestore },
      };
    default: {
      const unhandled: never = ask;
      throw new Error(`No question for ${String(unhandled)}`);
    }
  }
}

interface ProjectMenuProps {
  project: Project;
  /** Auto pilot's flip, on a phone, whose head has no switch. */
  autopilot?: AutopilotFlip;
}

export function ProjectMenu({ project, autopilot }: ProjectMenuProps) {
  // Each write answers once every query is read again, the list's and the head's.
  const { mutateAsync: join } = usePostProjectsMembershipByProjectId(UNTIL_READ);
  const { mutateAsync: leave } = useDeleteProjectsMembershipByProjectId(UNTIL_READ);
  const { mutateAsync: transition } = usePostProjectsTransitionsByProjectId(UNTIL_READ);
  const path = { project_id: project.id };
  return (
    <StandingMenu
      project={project}
      autopilot={autopilot}
      onJoin={() => join({ path })}
      onLeave={() => leave({ path })}
      onTransition={(kind) => transition({ path, body: { kind } })}
    />
  );
}

interface StandingMenuProps extends ProjectMenuProps {
  /** Writes the person's Join, and answers once the list and the head are read again, or is refused, which the query client has toasted by then. */
  onJoin: () => Promise<unknown>;
  /** Writes their Leave, answering as `onJoin` does. */
  onLeave: () => Promise<unknown>;
  /** Writes what a dialog confirmed, answering as `onJoin` does. */
  onTransition: (kind: Kind) => Promise<unknown>;
}

/** The menu itself, its items by the project's standing, with its toasts and its dialogs. */
export function StandingMenu({ project, autopilot, onJoin, onLeave, onTransition }: StandingMenuProps) {
  const { showSuccess } = useToast();
  // Each is a press that writes, one at a time across the app (use-press.ts).
  const press = usePress();
  const [asking, setAsking] = useState<Ask | null>(null);
  // The item that opened a dialog is gone once it is chosen: the focus goes back to the menu's button.
  const menuButton = useRef<HTMLButtonElement>(null);
  const name = project.name ?? 'New project';

  const membership = (form: 'project.join' | 'project.leave', toast: string) => {
    press.run(() => {
      trackFormSubmit(form);
      return (form === 'project.join' ? onJoin : onLeave)().then(
        () => {
          trackFormSuccess(form);
          showSuccess(toast);
        },
        () => trackFormError(form),
      );
    });
  };

  const confirm = (ask: Ask, kind: Kind) => {
    press.run(() => {
      const form = `project.${ask}`;
      trackFormSubmit(form, { kind });
      return onTransition(kind).then(
        () => {
          trackFormSuccess(form, { kind });
          setAsking(null);
        },
        () => trackFormError(form, { kind }),
      );
    });
  };

  if (project.state === 'adopted') return null;
  const asked = asking && question(asking, project);
  return (
    <>
      <Menu
        label="The project’s menu"
        anchorClassName="head-icon"
        testId="project.menu"
        trigger={({ open, toggle }) => (
          <button
            ref={menuButton}
            type="button"
            className="btn btn-ghost btn-sm btn-icon"
            title="More"
            aria-label="The project’s menu"
            aria-haspopup="menu"
            aria-expanded={open}
            onClick={toggle}
            data-testid="project.menu.button"
          >
            <Ellipsis className="icon" aria-hidden="true" />
          </button>
        )}
      >
        {project.archived ? (
          <MenuItem icon={ArchiveRestore} onSelect={() => setAsking('bring-back')} testId="project.menu.bring-back">
            Bring back
          </MenuItem>
        ) : (
          <>
            {autopilot && project.state === 'open' && <AutopilotRow flip={autopilot} />}
            {project.member ? (
              <MenuItem
                icon={UserMinus}
                onSelect={() =>
                  membership(
                    'project.leave',
                    project.state === 'finished' ? `You left ${name}.` : `You left ${name}. It moves to Other projects.`,
                  )
                }
                testId="project.menu.leave"
              >
                Leave the project
              </MenuItem>
            ) : (
              <MenuItem icon={UserPlus} onSelect={() => membership('project.join', `You joined ${name}.`)} testId="project.menu.join">
                Join the project
              </MenuItem>
            )}
            {project.state === 'open' && (
              <MenuItem icon={Flag} onSelect={() => setAsking('finish')} testId="project.menu.finish">
                Finish the project…
              </MenuItem>
            )}
            {project.state === 'finished' && (
              <MenuItem icon={RotateCcw} onSelect={() => setAsking('reopen')} testId="project.menu.reopen">
                Reopen the project
              </MenuItem>
            )}
            {project.unattended && (
              <MenuItem icon={BotOff} onSelect={() => setAsking('take-over')} testId="project.menu.take-over">
                Take the project over
              </MenuItem>
            )}
            <MenuItem icon={Archive} onSelect={() => setAsking('archive')} testId="project.menu.archive">
              Archive the project
            </MenuItem>
          </>
        )}
      </Menu>
      {autopilot?.question && <AutopilotDialog question={autopilot.question} returnFocus={menuButton} />}
      {asking && asked && (
        <ConfirmDialog
          title={
            <>
              {asked.verb} <LinkedText text={name} />
              {asked.particle && ` ${asked.particle}`}?
            </>
          }
          lines={asked.lines}
          note={asked.note}
          act={asked.act}
          pending={press.held !== null}
          onConfirm={() => confirm(asking, asked.kind)}
          onCancel={() => setAsking(null)}
          returnFocus={menuButton}
          testId={`project.${asking}-dialog`}
        />
      )}
    </>
  );
}
