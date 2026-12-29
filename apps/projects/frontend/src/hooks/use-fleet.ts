/**
 * The fleet's environments, live (F176.3, F177.12), as GET /api/projects/ui/environments reads
 * them: as Pilot last read them, kept while the controller does not answer. The server's
 * `fleet_changed` carries the environments that came or changed, whole, and the ids of those that
 * left, written over the read; one heard while a read is under way reads again, so that the read it
 * lands on holds it. The fleet is read again each time the stream comes up, and as a screen that
 * shows it mounts, so that a change while nothing showed it is not missed. `undefined` until the
 * first read lands.
 */

import { useEffect } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useSseContext } from '@/contexts/sse-context';
import { useGetEnvironments } from '@/lib/api/generated/hooks';
import { patchFleet, type Fleet, type FleetEnvironment } from '@/lib/fleet';
import { patchQueryData } from '@/lib/patch-query';

/** The server's event, `{"environments": [...], "left": [env_id, ...]}`. */
const EVENT = 'fleet_changed';
const KEY = ['getEnvironments', undefined];

interface FleetChanged {
  environments: FleetEnvironment[];
  left: string[];
}

export function useFleet(): Fleet | undefined {
  const queryClient = useQueryClient();
  const { isConnected, addEventListener } = useSseContext();
  const query = useGetEnvironments();

  useEffect(
    () =>
      addEventListener(EVENT, (data) => {
        const { environments, left } = data as FleetChanged;
        patchQueryData<Fleet>(queryClient, KEY, (fleet) => (fleet === undefined ? undefined : patchFleet(fleet, environments, left)));
        if (queryClient.isFetching({ queryKey: KEY, exact: true }) > 0) void queryClient.invalidateQueries({ queryKey: KEY, exact: true });
      }),
    [addEventListener, queryClient],
  );

  useEffect(() => {
    if (isConnected) void queryClient.invalidateQueries({ queryKey: KEY, exact: true }, { cancelRefetch: false });
  }, [isConnected, queryClient]);

  return query.data;
}

/** Reads the fleet as the browser holds it when called: a press checks it before it sends (F177.12). */
export function useFleetNow(): () => Fleet | undefined {
  const queryClient = useQueryClient();
  return () => queryClient.getQueryData<Fleet>(KEY);
}
