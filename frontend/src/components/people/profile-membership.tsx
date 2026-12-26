/**
 * The profile page's switch *Join projects started on my behalf* (F134.2): on, the person is a
 * member of every project a call to Pilot starts.
 */

/** The switch, on by default; `onTurn` turns it. */
export function JoinCallsSwitch({ on, onTurn }: { on: boolean; onTurn: (on: boolean) => void }) {
  return (
    <>
      <button type="button" className="switch" role="switch" aria-checked={on} onClick={() => onTurn(!on)} data-testid="profile.join-calls">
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
