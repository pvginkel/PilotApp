/**
 * The project is ready (F48.3): Create project's box at the timeline's foot while the timeline
 * names the setup the project is ready after, stuck there over what scrolls under it and standing
 * at the timeline's end once scrolled there, on the phone and the desktop. Its Resume makes the
 * `resumed` transition, by the person, as the status icon's does (F141.2), a press that writes
 * (F148) that starts Pilot's work, its play the job's mark under the mouse (F59.3); the timeline
 * read after it names no setup, and the box is gone.
 */

import { Play } from 'lucide-react';
import { BusyIcon } from '@/components/shared/busy-icon';
import { ReadyBox } from '@/components/shared/ready-box';
import { usePress } from '@/hooks/use-press';

/** `onResume` writes the resume, and answers once the timeline is read again. */
export function ProjectReady({ onResume }: { onResume: () => Promise<void> }) {
  const press = usePress();
  const pending = press.held !== null;
  const act = () => {
    press.run(onResume)?.catch(() => undefined);
  };
  return (
    <ReadyBox stuck testId="timeline.ready">
      <button
        type="button"
        className="btn btn-primary btn-sm"
        aria-disabled={pending || undefined}
        title="Resume the project: Pilot starts on its plan"
        onClick={act}
        data-testid="timeline.ready.resume"
      >
        <BusyIcon busy={pending} starts>
          <Play className="icon" aria-hidden="true" />
        </BusyIcon>
        Resume
      </button>
      <span data-testid="timeline.ready.line">The project is set up and ready to start.</span>
    </ReadyBox>
  );
}
