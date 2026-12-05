/**
 * The env chip, a work item's on the timeline (work.tsx) and its session log's head
 * (session-log-overlay.tsx), and a conversation's on its box and its transcript's head
 * (conversation.tsx, conversation-overlay.tsx): the environment's name, its full name its tooltip,
 * going nowhere. On a phone it is its icon alone, which nothing hovers: a button named after the
 * environment, whose tap shows the full name in a popover under it, closed by a tap outside it, Esc
 * or the icon (shared.css).
 */

import { Server } from 'lucide-react';
import { Popover } from '@/components/shared/popover';

/** `testId` names the chip; its popover and its icon take it with `.popover` and `.icon`. */
export function EnvironmentChip({ name, testId }: { name: string; testId: string }) {
  return (
    <span className="chip mono env" title={name} data-testid={testId}>
      <span className="chip-label">{name}</span>
      <Popover
        label={name}
        anchorClassName="env-anchor"
        className="env-pop"
        testId={`${testId}.popover`}
        trigger={({ open, toggle }) => (
          <button
            type="button"
            className="env-icon"
            onClick={toggle}
            aria-label={name}
            aria-haspopup="dialog"
            aria-expanded={open}
            data-testid={`${testId}.icon`}
          >
            <Server className="icon" aria-hidden="true" />
          </button>
        )}
      >
        {name}
      </Popover>
    </span>
  );
}
