/**
 * The presses on what may be pre-approved for the week's next halt (F196.5, F135.11), from the
 * usage ring's popover. A press asks for what its button shows: to give this overrule, for the halt
 * the section's heading names, in the place of the one given, or to take back the one drawn as
 * given, by its id. It is a press that writes, one at a time across the app (use-press.ts), held
 * until the week's usage is read again, so that the section then shows what is so, also after a
 * refusal, which the query client toasts in the API's words (UI-2). One that lands shows no toast.
 * Its form events are `shell.usage.give`'s and `shell.usage.take-back`'s.
 */

import { useQueryClient } from '@tanstack/react-query';
import { usePress } from '@/hooks/use-press';
import { USAGE_KEY, type Usage } from '@/hooks/use-usage';
import { usePostQuotaOverrules, usePostQuotaOverrulesTakeBackByOverruleId } from '@/lib/api/generated/hooks';
import { UNTIL_READ } from '@/lib/api/until-read';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';

export type Ahead = NonNullable<Usage['ahead']>;
type OverruleKind = Ahead['offers'][number]['kind'];

export interface AheadPress {
  /** The press on the button of `kind`, as `ahead` draws it. */
  onPress: (ahead: Ahead, kind: OverruleKind) => void;
  /** The kind whose button's press waits; null while none does. */
  held: string | null;
}

export function useUsageAhead(): AheadPress {
  const queryClient = useQueryClient();
  const give = usePostQuotaOverrules(UNTIL_READ);
  const takeBack = usePostQuotaOverrulesTakeBackByOverruleId(UNTIL_READ);
  const press = usePress();
  const onPress = ({ ahead_of, given }: Ahead, kind: OverruleKind) => {
    press.run(() => {
      const taken = given?.kind === kind;
      const form = taken ? 'shell.usage.take-back' : 'shell.usage.give';
      trackFormSubmit(form, { kind });
      const written: Promise<unknown> = taken ? takeBack.mutateAsync({ path: { overrule_id: given.id } }) : give.mutateAsync({ body: { kind, ahead_of } });
      return written.then(
        () => trackFormSuccess(form, { kind }),
        () => {
          trackFormError(form, { kind });
          return queryClient.invalidateQueries({ queryKey: USAGE_KEY, exact: true });
        },
      );
    }, kind);
  };
  return { onPress, held: press.held };
}
