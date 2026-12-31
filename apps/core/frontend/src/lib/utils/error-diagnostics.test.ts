/** The detail of an error that its toast's copy button puts on the clipboard (error-diagnostics.ts). */

import { expect, test } from 'vitest';
import { serializeErrorDiagnostics } from '@/lib/utils/error-diagnostics';

test('an error’s detail names it and its words', () => {
  expect(serializeErrorDiagnostics(new Error('the tent is torn'))).toContain('Error: the tent is torn');
});
