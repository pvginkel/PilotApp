/**
 * The profile page (F134, opened from the profile menu, F126), its three switches' reads and writes held here
 * and drawn by profile-page.tsx. On a phone it lies over the home, the arrow to the home alone at
 * its top-left.
 */

import { createFileRoute } from '@tanstack/react-router';
import { ProfilePage } from '@/components/people/profile-page';
import { HomeButton } from '@/components/shell/home-head';
import { useDeviceNotifications } from '@/hooks/use-device-notifications';
import { usePhone } from '@/hooks/use-phone';
import { useOverHome } from '@/hooks/use-phone-home';
import { useProfileSwitches } from '@/hooks/use-profile-switches';
import { usePerson } from '@/hooks/use-self';

export const Route = createFileRoute('/_shell/profile')({
  component: Profile,
});

function Profile() {
  const person = usePerson();
  const phone = usePhone();
  const home = useOverHome(phone);
  const device = useDeviceNotifications(person.handle);
  const { turnAlarms, joinCalls, turnJoinCalls } = useProfileSwitches();
  return (
    <>
      {phone && (
        <div className="home-bar">
          <HomeButton onHome={home} />
        </div>
      )}
      <ProfilePage person={person} device={device} onTurnAlarms={turnAlarms} joinCalls={joinCalls} onTurnJoinCalls={turnJoinCalls} />
    </>
  );
}
