/**
 * The usage ring as this page mounts it, before the avatar in the top bar and in the head of a phone's home (F196.1):
 * Agents' own, of its library (pilot-agents-ui), with what the library asks of a page. That is the client of its owner's
 * API, the page's one press that writes (F148), and where its popover stands in Esc's order. Its events are followed for
 * it for as long as the page is open (use-usage-told.ts).
 */

import { UsageRing } from 'pilot-agents-ui';
import { LAYERS, usePress } from 'pilot-ui';
import { agents } from '@/exceptions/agents-client';

/** Under every other thing of the page's that Esc closes. */
const LAYER = LAYERS.popover - 1;

export function AgentsUsageRing() {
  return <UsageRing agents={agents} press={usePress()} layer={LAYER} />;
}
