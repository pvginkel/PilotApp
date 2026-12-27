/**
 * The overrule of the week's halt (F135.2), which the gold bar offers: what a press on it writes. It
 * answers with the overrule as the server made it, whose target may lie past the one the page last
 * heard of, and is refused where the server refuses it, which the query client has toasted by then in
 * the API's words (UI-2). Its form's events are `shell.overrule`'s.
 */

import type { Condition } from '@/hooks/use-conditions';
import { written } from '@/hooks/use-item-writes';
import { usePostQuotaOverrules } from '@/lib/api/generated/hooks';

export type OverruleKind = NonNullable<Condition['offer']>;

/** An overrule as it was made. */
interface Overrule {
  kind: OverruleKind;
  /** The allowance's target, a fraction; none for running the quota out. */
  target: number | null;
}

export type MakeOverrule = (kind: OverruleKind) => Promise<Overrule>;

export function useOverrule(): MakeOverrule {
  const { mutateAsync } = usePostQuotaOverrules();
  return (kind) => written('shell.overrule', { kind }, () => mutateAsync({ body: { kind } }));
}
