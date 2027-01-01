/**
 * The profile page's row for this browser's notifications (F146.1), a switch: on subscribes the browser, and off
 * unsubscribes it and leaves its permission granted.
 */

import { ProfileSwitch } from '@/components/people/profile-switch';
import type { DeviceNotifications } from '@/exceptions/device-notifications';

export function DeviceRow({ unavailable, on, blocked, busy, turnOn, turnOff }: DeviceNotifications) {
  const note =
    unavailable === 'no-key'
      ? 'This deployment of Pilot sends no notifications.'
      : unavailable === 'unsupported'
        ? 'This browser cannot show Pilot’s notifications.'
        : blocked
          ? 'This browser blocks Pilot’s notifications: its site settings for Pilot unblock them.'
          : 'A notification on this device of what waits on you in your projects, and of the alarms.';
  return (
    <>
      <dt>Notifications</dt>
      <dd>
        <ProfileSwitch
          words="Notify me on this device"
          on={on === true}
          isDisabled={unavailable !== null || on === null || busy}
          onTurn={(next) => (next ? turnOn() : turnOff())}
          note={note}
          testId="profile.device"
        />
      </dd>
    </>
  );
}
