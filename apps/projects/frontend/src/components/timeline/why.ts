/** Why Pilot asks a confirmation, in the page's own words (F22.1), as its head has it (item-head.tsx). */

import type { Block } from '@/hooks/use-timeline';

type Reason = NonNullable<Block['because']>;

/**
 * Why Pilot asks, said plainly, never in the grants table's terms (F22.1, ui-conventions): the line
 * and its tooltip, by the Confirmation Reason's code.
 */
const WHY: Partial<Record<string, { label: string; tooltip: string }>> = {
  'auto-pilot-off': {
    label: 'Auto pilot off',
    tooltip: 'Pilot asks because auto pilot is off; under auto pilot it would go ahead',
  },
  rider: {
    label: 'Auto pilot off: other commits go too',
    tooltip: "The push carries commits that are not this project's; under auto pilot it would go ahead",
  },
  irreversible: {
    label: 'Always asks: cannot be undone',
    tooltip: 'Pilot asks for an act that cannot be undone, even under auto pilot',
  },
  'product-hold': {
    label: 'Always asks: you held this back',
    tooltip: 'You held this back; Pilot asks even under auto pilot',
  },
  'self-approval': {
    label: 'Always asks: overrules a check',
    tooltip: 'Going ahead would overrule a hold or a failed check; Pilot asks even under auto pilot',
  },
  'standing-grant': {
    label: 'Always asks: a lasting permission',
    tooltip: 'The permission would outlast the project or reach past it; Pilot asks even under auto pilot',
  },
};

/** A reason a migration adds after these reads as the record names it until it has its words here. */
export function whyOf(because: Reason) {
  return WHY[because.code] ?? { label: because.name, tooltip: because.description };
}
