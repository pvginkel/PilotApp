/** Why Pilot asks a confirmation, as its head says it (F22.1); that these codes are the record's is backend/tests/models/test_reference.py's. */

import { expect, test } from 'vitest';
import { whyOf } from '@/components/timeline/why';
import { because } from '@/testing/timeline';

test('says plainly why Pilot asks, on every ground the record holds, never in the grants table’s terms', () => {
  const grounds = {
    'auto-pilot-off': { label: 'Auto pilot off', tooltip: 'Pilot asks because auto pilot is off; under auto pilot it would go ahead' },
    rider: {
      label: 'Auto pilot off: other commits go too',
      tooltip: "The push carries commits that are not this project's; under auto pilot it would go ahead",
    },
    irreversible: { label: 'Always asks: cannot be undone', tooltip: 'Pilot asks for an act that cannot be undone, even under auto pilot' },
    'product-hold': { label: 'Always asks: you held this back', tooltip: 'You held this back; Pilot asks even under auto pilot' },
    'self-approval': {
      label: 'Always asks: overrules a check',
      tooltip: 'Going ahead would overrule a hold or a failed check; Pilot asks even under auto pilot',
    },
    'standing-grant': {
      label: 'Always asks: a lasting permission',
      tooltip: 'The permission would outlast the project or reach past it; Pilot asks even under auto pilot',
    },
  };
  expect(Object.fromEntries(Object.keys(grounds).map((code) => [code, whyOf(because(code))]))).toEqual(grounds);
});
