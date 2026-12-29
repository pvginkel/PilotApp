/**
 * The profile page's switch *Join projects started on my behalf* (F134.2): on, the person is a
 * member of every project a call to Pilot starts.
 */

import { cn } from '@/lib/utils';

/** The switch, on by default; `onTurn` turns it. Until it is read, `on` null, its place stands empty: it would be wrong on or off. */
export function JoinCallsSwitch({ on, onTurn }: { on: boolean | null; onTurn: (on: boolean) => void }) {
  return (
    <>
      <button
        type="button"
        className={cn('switch', on === null && 'invisible')}
        role="switch"
        aria-checked={on === true}
        onClick={() => onTurn(!on)}
        data-testid="profile.join-calls"
      >
        <span className="track">
          <span className="knob" />
        </span>
        Join projects started on my behalf
      </button>
      <p data-testid="profile.join-calls.note">
        A member, from its start, of every project a session outside Pilot starts here. Off, only of one started for
        you by name.
      </p>
    </>
  );
}
