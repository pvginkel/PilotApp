/**
 * The offer of this browser's notifications (F146.2): a gold line across the full width of the page's top, over the top
 * bar off a phone and over the gold bar's lines on one, at a browser's first open while its notifications are off and its
 * permission not refused. Turn on asks the permission from its press. Once Turn on or Not now was pressed, or the profile
 * page's switch has turned them on, it never shows in that browser again.
 */

import { BellRing } from 'lucide-react';
import { useSetting } from 'pilot-ui';
import { OFFERED, useDeviceNotifications } from '@/exceptions/device-notifications';

const FORM = 'shell.notifications-offer';

export function NotificationsOffer({ handle }: { handle: string }) {
  const { unavailable, on, blocked, turnOn } = useDeviceNotifications(handle);
  return <Offer available={unavailable === null} on={on} blocked={blocked} onTurnOn={() => turnOn(FORM)} />;
}

interface OfferProps {
  /** Whether notifications can reach this browser at all. */
  available: boolean;
  /** Whether they are on; null until read. */
  on: boolean | null;
  /** The browser's permission refused. */
  blocked: boolean;
  onTurnOn: () => void;
}

/** The offer, while this browser has not had it answered. */
export function Offer({ available, on, blocked, onTurnOn }: OfferProps) {
  const [offered, keepOffered] = useSetting(OFFERED);
  if (!available || on !== false || blocked || offered) return null;
  return (
    <div className="notifications-offer" role="region" aria-label="Notifications" data-testid="shell.notifications-offer">
      <div className="gold-line">
        <BellRing className="icon" aria-hidden="true" />
        <div className="gold-body">
          <p>
            <strong>Turn on notifications on this device?</strong> Pilot tells you here what waits on you in your
            projects.
          </p>
          <div className="gold-actions">
            <button
              type="button"
              className="gold-btn"
              onClick={() => {
                keepOffered(true);
                onTurnOn();
              }}
              data-testid="shell.notifications-offer.on"
            >
              Turn on
            </button>
            <button type="button" className="gold-btn" onClick={() => keepOffered(true)} data-testid="shell.notifications-offer.not-now">
              Not now
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
