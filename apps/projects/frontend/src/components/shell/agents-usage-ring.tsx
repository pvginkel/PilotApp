/**
 * The usage ring as this page mounts it, in the top bar and in a phone's home's head (F196.1): Agents' own, of its
 * library (pilot-agents-ui), with what the library asks of a page. That is the client of its owner's API, the page's
 * one press that writes (F148), and where its popover stands in Esc's order. The shell follows the usage for it
 * (_shell.tsx).
 */

import { UsageRing } from 'pilot-agents-ui';
import { useAgentsClient } from '@/hooks/use-agents-client';
import { usePress } from '@/hooks/use-press';
import { APP_LAYERS } from '@/lib/keys';

export function AgentsUsageRing() {
  return <UsageRing agents={useAgentsClient()} press={usePress()} layer={APP_LAYERS.usage} />;
}
