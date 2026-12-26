/**
 * The profile page's notification settings: the switch of this browser's notifications (F146.1)
 * and, beside it, the alarms switch, the person's on every browser (F142.1).
 */

import type { DeviceNotifications } from '@/hooks/use-device-notifications';

/** "Notify me on this device": on subscribes this browser, off unsubscribes it and leaves its permission granted. */
export function DeviceSwitch({ unavailable, on, blocked, busy, turnOn, turnOff }: DeviceNotifications) {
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
      <button
        type="button"
        className="switch"
        role="switch"
        aria-checked={on === true}
        disabled={unavailable !== null || on === null || busy}
        onClick={() => (on ? turnOff() : turnOn())}
        data-testid="profile.device"
      >
        <span className="track">
          <span className="knob" />
        </span>
        Notify me on this device
      </button>
      <p data-testid="profile.device.note">{note}</p>
    </>
  );
}

/** The alarms switch, on by default; `onTurn` turns it. */
export function AlarmsSwitch({ on, onTurn }: { on: boolean; onTurn: (on: boolean) => void }) {
  return (
    <>
      <button type="button" className="switch" role="switch" aria-checked={on} onClick={() => onTurn(!on)} data-testid="profile.alarms">
        <span className="track">
          <span className="knob" />
        </span>
        Send me alarms
      </button>
      <p data-testid="profile.alarms.note">
        A notification while Pilot cannot reach KubeCoder for five minutes, or while the week&rsquo;s usage limit halts
        the work, on every device whose notifications are on.
      </p>
    </>
  );
}
