/**
 * Rename in place in the Environments popup (F177.11), KubeCoder's (its `extension.ts`,
 * `rename()`): the menu's Rename puts the name's field in its row, filled with the current name and
 * selected, KubeCoder's prompt under it. Enter, or leaving the field, renames, Esc does not; ended
 * by a key, the focus goes to the row's ⋯, else the popup (the row's), and by a press it stays
 * where the press put it. The value is sent as typed, the rules the controller's: trimmed, at most
 * 64 characters, an empty one showing the id again, one another environment has refused. The
 * rename reads the fleet first, and on an environment it no longer holds, or one deleting now,
 * toasts and sends nothing; a refusal is a toast, "Could not rename <name> — <cause>"
 * (`use-env-acts.ts`). The new name reaches the rows, the picker and the pick line as KubeCoder
 * reports it.
 */

import { useId, useLayoutEffect, useRef } from 'react';
import { useEnvCheck, useEnvRename, type EnvActs } from '@/hooks/use-env-acts';
import { RENAME_PROMPT } from '@/lib/env-actions';
import { labelOf, type FleetEnvironment } from '@/lib/fleet';

interface RenameFieldProps {
  environment: FleetEnvironment;
  /** What it reads as it ends, and the rename it writes. */
  acts: EnvActs;
  /** Its end, before the rename is sent: `keyed` where a key ended it. */
  onEnd: (keyed: boolean) => void;
  /** The row's: the field's is `<testId>.rename`. */
  testId: string;
}

export function RenameField({ environment, acts, onEnd, testId }: RenameFieldProps) {
  const check = useEnvCheck(acts);
  const rename = useEnvRename(acts);
  const field = useRef<HTMLInputElement>(null);
  const ended = useRef(false);
  const prompt = useId();
  useLayoutEffect(() => {
    field.current!.focus({ preventScroll: true });
    field.current!.select();
  }, []);

  const end = (renames: boolean, keyed: boolean) => {
    if (ended.current) return;
    ended.current = true;
    const name = field.current!.value;
    onEnd(keyed);
    if (!renames) return;
    const now = check(environment, 'rename');
    if (now !== null) rename(now, name);
  };

  return (
    <span className="ek-rename">
      <input
        ref={field}
        type="text"
        className="ek-input"
        defaultValue={environment.name ?? ''}
        aria-label={`Rename ${labelOf(environment)}`}
        aria-describedby={prompt}
        autoComplete="off"
        spellCheck={false}
        onKeyDown={(event) => {
          if (event.key === 'Enter') {
            event.preventDefault();
            end(true, true);
          } else if (event.key === 'Escape') {
            event.preventDefault();
            end(false, true);
          }
        }}
        onBlur={() => end(true, false)}
        data-testid={`${testId}.rename`}
      />
      <span id={prompt} className="ek-hint" data-testid={`${testId}.rename.prompt`}>
        {RENAME_PROMPT}
      </span>
    </span>
  );
}
