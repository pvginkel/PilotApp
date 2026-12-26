/**
 * The handle step (F137): at a first sign-in it stands under the top bar, on a phone under its
 * block of colour, in place of the app, which opens once the person has chosen their handle. It
 * writes the handle that its page (handle-page.tsx) takes; a refused one's reason is the API's,
 * toasted by the query client.
 */

import { useEffect } from 'react';
import { HandlePage } from '@/components/people/handle-page';
import type { Self } from '@/hooks/use-self';
import { usePostPeopleSelfHandle } from '@/lib/api/generated/hooks';
import { trackFormError, trackFormOpen, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';

const FORM_ID = 'people.handle';

export function HandleStep({ self }: { self: Self }) {
  const choose = usePostPeopleSelfHandle();
  useEffect(() => trackFormOpen(FORM_ID), []);

  const onChoose = (handle: string) => {
    trackFormSubmit(FORM_ID, { handle });
    return choose.mutateAsync({ body: { handle } }).then(
      () => trackFormSuccess(FORM_ID, { handle }),
      () => trackFormError(FORM_ID, { handle }),
    );
  };

  // Still choosing once chosen, while the person is read again with their handle.
  return <HandlePage prefill={self.handle_prefill ?? ''} choosing={choose.isPending || choose.isSuccess} onChoose={onChoose} />;
}
