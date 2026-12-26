/**
 * The auto pilot mark (F4.4; ui-conventions, "The auto pilot mark"), on an open confirmation the
 * switch would answer while its project's auto pilot is off: in a confirmation card's head after
 * the time, in a confirmation block's head beside its kind, in a document inline and in the
 * overlay, and on a document's card as a chip counting such blocks. Its icon is auto pilot's
 * (`autopilot-icon.tsx`), bare, in the time's grey, at a kind icon's size.
 */

import { AutopilotIcon } from '@/components/shared/autopilot-icon';

const HANDLES_THIS = 'Auto pilot will handle this for you';
const HANDLES_THESE = 'Auto pilot will handle these for you';

/** The mark in a head, its hover saying what it means. */
export function AutopilotMark({ testId }: { testId: string }) {
  return (
    <span className="ap-may" title={HANDLES_THIS} data-testid={testId}>
      <AutopilotIcon />
    </span>
  );
}

/** A document card's chip beside its counts: the mark and "<count> auto pilot may take". */
export function AutopilotChip({ count }: { count: number }) {
  return (
    <span className="chip ap-may" title={count > 1 ? HANDLES_THESE : HANDLES_THIS} data-testid="timeline.item.autopilot-chip">
      <AutopilotIcon />
      {`${count} auto pilot may take`}
    </span>
  );
}
