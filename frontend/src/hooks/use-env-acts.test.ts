/** A refusal's words in an environment's toasts; the toasts themselves are tests/chats/popup-buttons.spec.ts's. */

import { expect, test } from 'vitest';
import { causeOf } from '@/hooks/use-env-acts';

test('a refusal gives the controller’s title and its detail', () => {
  const [title, detail] = ['Too many environments', 'The node runs as many as it may.'];
  expect(causeOf({ reason: title, detail })).toBe(`${title} — ${detail}`);
  expect(causeOf({ reason: title, detail: null })).toBe(title);
  expect(causeOf({ reason: null, detail: null })).toBe('Failed');
});
