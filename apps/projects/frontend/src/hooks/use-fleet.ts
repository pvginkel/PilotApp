/**
 * The fleet's environments, live (F176.3, F177.12), as GET /api/projects/ui/environments reads
 * them: as Pilot last read them, kept while the controller does not answer. The server's
 * `fleet_changed` carries the environments that came or changed, whole, and the ids of those that
 * left, written over the read; one heard while a read is under way reads again, so that the read it
 * lands on holds it. The fleet is read again as a screen that shows it mounts, so that a change while
 * nothing showed it is not missed, and each time the stream is back (`channels.ts`). `undefined` until
 * the first read lands.
 */

import { useEffect } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useGetEnvironments } from '@/lib/api/generated/hooks';
import { ENVIRONMENTS } from '@/lib/channel-names';
import { follow } from '@/lib/channels';
import { patchFleet, type Fleet, type FleetEnvironment } from '@/lib/fleet';
import { patchQueryData } from '@/lib/patch-query';
import { readAgain } from '@/lib/read-again';

const KEY = ['getEnvironments', undefined];

/** What `fleet_changed` carries: those that came or changed, and the ids of those that left. */
interface FleetChanged {
  environments: FleetEnvironment[];
  left: string[];
}

export function useFleet(): Fleet | undefined {
  const queryClient = useQueryClient();
  const query = useGetEnvironments();

  useEffect(
    () =>
      follow([ENVIRONMENTS], {
        hears: {
          fleet_changed: (data) => {
            const { environments, left } = data as FleetChanged;
            patchQueryData<Fleet>(queryClient, KEY, (fleet) => (fleet === undefined ? undefined : patchFleet(fleet, environments, left)));
            if (queryClient.isFetching({ queryKey: KEY, exact: true }) > 0) readAgain({ queryKey: KEY, exact: true });
          },
        },
        live: () => readAgain({ queryKey: KEY, exact: true }),
      }),
    [queryClient],
  );

  return query.data;
}

/** Reads the fleet as the browser holds it when called: a press checks it before it sends (F177.12). */
export function useFleetNow(): () => Fleet | undefined {
  const queryClient = useQueryClient();
  return () => queryClient.getQueryData<Fleet>(KEY);
}
