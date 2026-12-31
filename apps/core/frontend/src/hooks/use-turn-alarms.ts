/** Turns the person's alarms switch (F142.1), which Core has with the person. Its form's events are `people.alarms`'s. */

import { usePutPeopleSelfAlarms } from '@/lib/api/generated/hooks';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';

const FORM_ID = 'people.alarms';

/** Settles once the person is read again, the switch turned, or Core has refused, which the query client toasts. */
export function useTurnAlarms(): (on: boolean) => Promise<void> {
  // With an `onSuccess` of its own the hook has the write wait for the read again.
  const { mutateAsync } = usePutPeopleSelfAlarms({ onSuccess: () => undefined });
  return (alarms) => {
    const fields = { alarms };
    trackFormSubmit(FORM_ID, fields);
    return mutateAsync({ body: fields }).then(
      () => trackFormSuccess(FORM_ID, fields),
      () => trackFormError(FORM_ID, fields),
    );
  };
}
