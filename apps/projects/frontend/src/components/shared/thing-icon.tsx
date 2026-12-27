/**
 * The icon of a thing a link of Pilot's names (F186.3): a task its step's mark, not started, in
 * progress or done; a note the sticky note; an item the icon the timeline draws for it (F12.1), a
 * document its most common ask's, by the kind the read answers; a block its kind's; one of the
 * project's own documents the Documents tab's; an attachment the attachments list's; the project
 * its own.
 */

import { createElement } from 'react';
import {
  BookText,
  Circle,
  CircleCheck,
  CircleDot,
  FileText,
  FolderKanban,
  NotebookText,
  Paperclip,
  StickyNote,
  type LucideIcon,
} from 'lucide-react';
import { blockKindOf, kindIconOf } from '@/components/timeline/kinds';
import type { Thing } from '@/hooks/use-permalink';

/** A project's icon, a link to it and the popover's line naming another project. */
export const ProjectIcon = FolderKanban;

const STEP_MARKS: Record<NonNullable<Thing['task']>['status'], LucideIcon> = {
  pending: Circle,
  in_progress: CircleDot,
  done: CircleCheck,
};

const DOCUMENTS: Record<NonNullable<Thing['role']>, LucideIcon> = {
  draft: FileText,
  handbook: NotebookText,
  journal: BookText,
};

function iconOf(thing: Thing): LucideIcon {
  switch (thing.kind) {
    case 'project':
      return ProjectIcon;
    case 'item':
      return kindIconOf(thing.item!.icon_kind);
    case 'block':
      // Only a block the draft dropped has no kind, and what is gone never draws its own icon.
      return blockKindOf({ kind: thing.block!.kind!, confirmation: thing.block!.confirmation }).icon;
    case 'task':
      return STEP_MARKS[thing.task!.status];
    case 'note':
      return StickyNote;
    case 'document':
      return DOCUMENTS[thing.role!];
    case 'attachment':
      return Paperclip;
    default: {
      const unhandled: never = thing.kind;
      return unhandled;
    }
  }
}

export function ThingIcon({ thing, className }: { thing: Thing; className?: string }) {
  return createElement(iconOf(thing), { className, 'aria-hidden': true });
}
