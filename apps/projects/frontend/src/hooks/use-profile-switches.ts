/**
 * The profile page's switches that are the person's on every browser: *Send me alarms* (F142.1), which
 * Core has with the person, and *Join projects started on my behalf* (F134.2), which is this app's own
 * and read here. While a switch's turn is under way, until it is read again, another of the same switch
 * does nothing.
 */

import { useTurnAlarms } from '@/hooks/use-self';
import { useGetPeopleSelfJoinCalls, usePutPeopleSelfJoinCalls } from '@/lib/api/generated/hooks';
import { UNTIL_READ } from '@/lib/api/until-read';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';

const ALARMS_FORM = 'people.alarms';
const JOIN_CALLS_FORM = 'people.join-calls';

interface ProfileSwitches {
  turnAlarms: (on: boolean) => void;
  /** Where *Join projects started on my behalf* stands; null until it is read. */
  joinCalls: boolean | null;
  turnJoinCalls: (on: boolean) => void;
}

export function useProfileSwitches(): ProfileSwitches {
  const alarms = useTurnAlarms();
  const { data: joining } = useGetPeopleSelfJoinCalls();
  const joinCalls = usePutPeopleSelfJoinCalls(UNTIL_READ);

  const turnAlarms = (on: boolean) => {
    if (alarms.isPending) return;
    const fields = { alarms: on };
    trackFormSubmit(ALARMS_FORM, fields);
    alarms.mutate(on, {
      onSuccess: () => trackFormSuccess(ALARMS_FORM, fields),
      onError: () => trackFormError(ALARMS_FORM, fields),
    });
  };

  const turnJoinCalls = (on: boolean) => {
    if (joinCalls.isPending) return;
    const fields = { join_calls: on };
    trackFormSubmit(JOIN_CALLS_FORM, fields);
    joinCalls.mutate(
      { body: fields },
      {
        onSuccess: () => trackFormSuccess(JOIN_CALLS_FORM, fields),
        onError: () => trackFormError(JOIN_CALLS_FORM, fields),
      },
    );
  };

  return { turnAlarms, joinCalls: joining?.join_calls ?? null, turnJoinCalls };
}
