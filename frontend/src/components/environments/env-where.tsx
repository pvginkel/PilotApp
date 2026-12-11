/**
 * An environment and a folder in one form wherever they show together (F176.14): the server icon
 * and the environment's name, or its id in mono where it has none; then the folder icon and the
 * folder by the cwd rule. Both in the face and size of the line they stand in, with no `·` between
 * them; the icons muted, 1.15em, 0.3em from their text; the two parts 0.8em apart, each cut with an
 * ellipsis where the line is short. Pilot's is its mark and "Pilot" in the same form, with no
 * folder (F181.1). The line's tooltip is the two as text (`whereText()`, `lib/fleet.ts`).
 */

import { Folder, Server } from 'lucide-react';
import { PilotIcon } from '@/components/shared/pilot-icon';
import { cwdLabel, labelOf, named, type FleetEnvironment } from '@/lib/fleet';
import { cn } from '@/lib/utils';
import './environments.css';

export function EnvWhere({ env, folder, testId }: { env: FleetEnvironment; folder: string; testId: string }) {
  return (
    <span className="env-where">
      <span className="ew-part">
        <Server className="icon" aria-hidden="true" />
        <span className={cn('ew-text', !named(env) && 'mono')} data-testid={`${testId}.env`}>
          {labelOf(env)}
        </span>
      </span>
      <span className="ew-part">
        <Folder className="icon" aria-hidden="true" />
        <span className="ew-text" data-testid={`${testId}.folder`}>
          {cwdLabel(folder)}
        </span>
      </span>
    </span>
  );
}

export function PilotWhere({ testId }: { testId: string }) {
  return (
    <span className="env-where">
      <span className="ew-part">
        <PilotIcon />
        <span className="ew-text" data-testid={`${testId}.pilot`}>
          Pilot
        </span>
      </span>
    </span>
  );
}
