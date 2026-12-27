/**
 * What may be pre-approved for the week's next halt, at the foot of the usage ring's popover
 * (F196.5, F135.11): under a heading that names the halt, "When the week reaches 90%", the
 * allowance and running the quota out, in the words of the gold bar's overrule. The one given is
 * drawn as given, with a check; a press on it takes it back, and a press on the other gives that
 * one in its place. At the second limit running it out stands alone, in its own half and place.
 * Nothing moves at a press: the check, and the spinner of a press that waits (F148), hang off the
 * label. Neither starts work, so neither carries Pilot's mark (F59.3).
 */

import { useLayoutEffect, useRef } from 'react';
import { Check } from 'lucide-react';
import { BusyIcon } from '@/components/shared/busy-icon';
import { focusLost } from '@/components/shared/pop-sheet';
import type { Ahead, AheadPress } from '@/hooks/use-usage-ahead';
import { cn } from '@/lib/utils';
import { overruleWords, sharePercent } from '@/lib/utils/status-labels';

interface UsageAheadProps extends AheadPress {
  ahead: Ahead;
}

export function UsageAhead({ ahead, onPress, held }: UsageAheadProps) {
  const heading = `When the week reaches ${sharePercent(ahead.ahead_of)}`;
  return (
    <section data-testid="shell.usage.ahead">
      <h3 data-testid="shell.usage.ahead.heading">{heading}</h3>
      <div className="usage-ahead" role="group" aria-label={heading}>
        {ahead.offers.map(({ kind, target }) => (
          <AheadButton
            key={kind}
            label={overruleWords(kind, target).label}
            given={ahead.given?.kind === kind}
            busy={held === kind}
            onPress={() => onPress(ahead, kind)}
            testId={`shell.usage.ahead.${kind}`}
          />
        ))}
      </div>
    </section>
  );
}

interface AheadButtonProps {
  label: string;
  given: boolean;
  /** Its press waits. */
  busy: boolean;
  onPress: () => void;
  testId: string;
}

function AheadButton({ label, given, busy, onPress, testId }: AheadButtonProps) {
  const button = useRef<HTMLButtonElement>(null);
  const focused = useRef(false);
  // Disabled while its press waits, it loses the keyboard's focus to the page, and has it back.
  useLayoutEffect(() => {
    if (busy || !focused.current) return;
    focused.current = false;
    if (focusLost()) button.current!.focus({ preventScroll: true });
  }, [busy]);
  return (
    <button
      ref={button}
      type="button"
      className={cn('btn btn-sm', given && 'btn-soft')}
      aria-pressed={given}
      disabled={busy}
      onClick={() => {
        focused.current = document.activeElement === button.current;
        onPress();
      }}
      data-testid={testId}
    >
      <span className="usage-ahead-label">
        <BusyIcon busy={busy}>{given && <Check className="icon" aria-hidden="true" />}</BusyIcon>
        {label}
      </span>
    </button>
  );
}
