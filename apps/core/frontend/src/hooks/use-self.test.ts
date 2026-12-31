/** What the page knows of its person, whom Core's API describes, beside what an app's page is told of them, whose shape is pilot-core-frame's. */

import type { Person } from 'pilot-core-frame';
import { expectTypeOf, test } from 'vitest';
import type { Self } from '@/hooks/use-self';

test('an app is told all that Core says of a person', () => {
  // The type check holds it (`pnpm check`).
  expectTypeOf<Person>().toEqualTypeOf<Self>();
});
