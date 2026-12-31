/**
 * The presses on what may be pre-approved for the week's next halt (F196.5, F135.11), from the
 * usage ring's popover. A press asks for what its button shows: to give this overrule, for the halt
 * the section's heading names, in the place of the one given, or to take back the one drawn as
 * given, by its id. It is the page's one press that writes, held until the week's usage is read
 * again, so that the section then shows what is so, also after a refusal. That one the page's query
 * client toasts, by what it has for every mutation, whose place an `onError` given here would take
 * (UI-2). One that lands shows no toast.
 */

import { useMutation, useQueryClient } from '@tanstack/react-query';
import type { AgentsClient, Press } from './page';
import type { Ahead, OverruleKind } from './usage';
import { USAGE_KEY } from './use-usage';

export interface AheadPress {
  /** The press on the button of `kind`, as `ahead` draws it. */
  onPress: (ahead: Ahead, kind: OverruleKind) => void;
  /** The kind whose button's press waits; null while none does. */
  held: string | null;
}

export function useUsageAhead(agents: AgentsClient, press: Press): AheadPress {
  const queryClient = useQueryClient();
  const give = useMutation({ mutationFn: (overrule: { kind: OverruleKind; ahead_of: number }) => agents.giveOverrule(overrule) });
  const takeBack = useMutation({ mutationFn: (id: number) => agents.takeBackOverrule(id) });
  const onPress = ({ ahead_of, given }: Ahead, kind: OverruleKind) => {
    press.run(() => {
      const written: Promise<unknown> = given?.kind === kind ? takeBack.mutateAsync(given.id) : give.mutateAsync({ kind, ahead_of });
      return written.catch(() => queryClient.invalidateQueries({ queryKey: USAGE_KEY, exact: true }));
    }, kind);
  };
  return { onPress, held: press.held };
}
