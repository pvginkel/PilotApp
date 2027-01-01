/**
 * The profile page (F134), opened from the avatar's menu (F126): a screen of the page's own, which stands alone, the
 * app's frame out of sight as it was. On a phone it lies over the home, an arrow back alone at its top-left. What it
 * shows is profile-page.tsx's.
 */

import { createFileRoute } from '@tanstack/react-router';
import { usePhone } from 'pilot-ui';
import { ProfilePage } from '@/components/people/profile-page';
import { BackBar } from '@/components/shell/bars';
import { useDeviceNotifications } from '@/exceptions/device-notifications';
import { useJoinCalls } from '@/exceptions/use-join-calls';
import { useOverHome } from '@/hooks/use-over-home';
import { isPerson, useSelf, type KnownPerson } from '@/hooks/use-self';
import { useTurnAlarms } from '@/hooks/use-turn-alarms';
import { browserHistory } from '@/lib/address';

export const Route = createFileRoute('/profile')({
  component: Profile,
});

function Profile() {
  const { data: self } = useSelf();
  const phone = usePhone();
  useOverHome(phone);
  return (
    <>
      {phone && <BackBar onBack={() => browserHistory.back()} />}
      {self && isPerson(self) && <PersonsProfile person={self} />}
    </>
  );
}

function PersonsProfile({ person }: { person: KnownPerson }) {
  return <ProfilePage person={person} onTurnAlarms={useTurnAlarms()} device={useDeviceNotifications(person.handle)} joinCalls={useJoinCalls()} />;
}
