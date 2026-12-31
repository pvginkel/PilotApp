/**
 * A press on the button of a condition (`ConditionButtonSchema` of pilot-core-client): a POST with no body to the address
 * that came with it, with the sign-in of whoever presses. That address, in the API of the app whose condition it is, is
 * the only one outside Core's own API that this page calls. The page shows what the app says that it did, or its words
 * for a refusal, which the query client toasts (UI-2). Its form's events are `shell.condition`'s.
 */

import { useMutation } from '@tanstack/react-query';
import { useToast } from '@/hooks/use-toast';
import { toApiError } from '@/lib/api/api-error';
import { appFetch } from '@/lib/api/fetch-extensions';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';

const FORM_ID = 'shell.condition';

/** Settles once the app has answered, whatever that is. */
export type PressCondition = (address: string) => Promise<void>;

/** What the app says that the press did. */
async function press(address: string): Promise<string> {
  const answer = await appFetch(new Request(address, { method: 'POST' }));
  if (answer.ok) return ((await answer.json()) as { done: string }).done;
  // Where the app is away its page server answers, and in no app's words.
  throw toApiError(await answer.json().catch(() => undefined), answer.status);
}

export function useConditionPress(): PressCondition {
  const { mutateAsync } = useMutation({ mutationFn: press });
  const { showSuccess } = useToast();
  return (address) => {
    trackFormSubmit(FORM_ID, { address });
    return mutateAsync(address).then(
      (done) => {
        showSuccess(done);
        trackFormSuccess(FORM_ID, { address });
      },
      () => trackFormError(FORM_ID, { address }),
    );
  };
}
