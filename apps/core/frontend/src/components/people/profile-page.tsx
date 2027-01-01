/**
 * What the profile page (F134) shows: who the person is and their handle, shown and not editable (F137), and the alarms
 * switch (F142.1), which is theirs on every browser. The rest are today's app's, and the page has them (src/exceptions/):
 * this browser's notifications, *Join projects started on my behalf*, and what Enter does in a chat in this browser.
 */

import { useRef } from 'react';
import { Avatar, ScrollBar, usePress } from 'pilot-ui';
import { ProfileSwitch } from '@/components/people/profile-switch';
import type { DeviceNotifications } from '@/exceptions/device-notifications';
import { DeviceRow } from '@/exceptions/device-row';
import { EnterSwitches } from '@/exceptions/enter-switches';
import { JoinCallsRow } from '@/exceptions/join-calls-row';
import type { JoinCalls } from '@/exceptions/use-join-calls';
import type { KnownPerson } from '@/hooks/use-self';

interface ProfilePageProps {
  person: KnownPerson;
  /** Turns the alarms switch; settles once the person is read again, or the turn is refused. */
  onTurnAlarms: (on: boolean) => Promise<void>;
  /** This browser's notifications, for the person. */
  device: DeviceNotifications;
  joinCalls: JoinCalls;
}

export function ProfilePage({ person, onTurnAlarms, device, joinCalls }: ProfilePageProps) {
  const page = useRef<HTMLDivElement>(null);
  const press = usePress();
  return (
    <div className="scroll-frame">
      <div ref={page} className="people-page scroll-view" data-testid="profile">
        <section>
          <h1>Profile</h1>
          <div className="profile-who">
            <Avatar who={{ name: person.name, initials: person.initials, slot: person.avatar_slot }} />
            <span data-testid="profile.name">{person.name}</span>
          </div>
          <dl className="profile-fields">
            <dt>Handle</dt>
            <dd>
              <span className="handle" data-testid="profile.handle">
                {person.handle}
              </span>
              <p>The short name that stands for you in Pilot&rsquo;s files. It cannot be changed.</p>
            </dd>
            <DeviceRow {...device} />
            <dt>Alarms</dt>
            <dd>
              <ProfileSwitch
                words="Send me alarms"
                on={person.alarms}
                onTurn={(on) => press.run(() => onTurnAlarms(on))}
                note="A notification while Pilot cannot reach KubeCoder for five minutes, or while the week’s usage limit halts the work, on every device whose notifications are on."
                testId="profile.alarms"
              />
            </dd>
            <JoinCallsRow {...joinCalls} />
            <EnterSwitches />
          </dl>
        </section>
      </div>
      <ScrollBar view={page} testId="profile.scrollbar" />
    </div>
  );
}
