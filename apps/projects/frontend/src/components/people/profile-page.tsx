/**
 * What the profile page (F134) shows: who the person is and their handle, shown and not editable
 * (F137); the switch of this browser's notifications (F146.1) and, beside it, the alarms switch
 * (F142.1) and the switch *Join projects started on my behalf* (F134.2).
 */

import { useRef } from 'react';
import { JoinCallsSwitch } from '@/components/people/profile-membership';
import { AlarmsSwitch, DeviceSwitch } from '@/components/people/profile-notifications';
import { Avatar } from '@/components/shared/avatar';
import { ScrollBar } from '@/components/shared/scroll-bar';
import type { DeviceNotifications } from '@/hooks/use-device-notifications';
import type { usePerson } from '@/hooks/use-self';

interface ProfilePageProps {
  person: ReturnType<typeof usePerson>;
  /** This browser's notifications, for the person. */
  device: DeviceNotifications;
  onTurnAlarms: (on: boolean) => void;
  /** Where *Join projects started on my behalf* stands; null until it is read. */
  joinCalls: boolean | null;
  onTurnJoinCalls: (on: boolean) => void;
}

export function ProfilePage({ person, device, onTurnAlarms, joinCalls, onTurnJoinCalls }: ProfilePageProps) {
  const page = useRef<HTMLDivElement>(null);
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
            <dt>Notifications</dt>
            <dd>
              <DeviceSwitch {...device} />
            </dd>
            <dt>Alarms</dt>
            <dd>
              <AlarmsSwitch on={person.alarms} onTurn={onTurnAlarms} />
            </dd>
            <dt>Projects</dt>
            <dd>
              <JoinCallsSwitch on={joinCalls} onTurn={onTurnJoinCalls} />
            </dd>
          </dl>
        </section>
      </div>
      <ScrollBar view={page} testId="profile.scrollbar" />
    </div>
  );
}
