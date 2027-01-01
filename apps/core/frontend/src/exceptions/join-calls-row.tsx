/**
 * The profile page's row for *Join projects started on my behalf* (F134.2), a switch, on by default: on, the person is a
 * member of every project that a call to Pilot starts.
 */

import { usePress } from 'pilot-ui';
import { ProfileSwitch } from '@/components/people/profile-switch';
import type { JoinCalls } from '@/exceptions/use-join-calls';

/** Until it is read the switch's place stands empty: it would be wrong on or off. */
export function JoinCallsRow({ on, onTurn }: JoinCalls) {
  const press = usePress();
  return (
    <>
      <dt>Projects</dt>
      <dd>
        <ProfileSwitch
          words="Join projects started on my behalf"
          on={on === true}
          isHidden={on === null}
          onTurn={(next) => press.run(() => onTurn(next))}
          note="A member, from its start, of every project a session outside Pilot starts here. Off, only of one started for you by name."
          testId="profile.join-calls"
        />
      </dd>
    </>
  );
}
