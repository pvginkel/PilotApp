/** A failed start's words in its toast; the toast itself is env-buttons.browser.test.tsx's. */

import { expect, test } from 'vitest';
import { causeOf } from '@/hooks/use-env-starts';

const FAILED = { env_id: 'lab-1', state: 'failed', status: null } as const;

test('a refused start gives the controller’s title and its detail, else the failure’s reason', () => {
  const [title, detail] = ['No environment limit is set', 'The node has no limit of its own.'];
  expect(causeOf({ ...FAILED, title, detail, reason: title })).toBe(`${title} — ${detail}`);
  expect(causeOf({ ...FAILED, title, detail: null, reason: title })).toBe(title);
  expect(causeOf({ ...FAILED, title: null, detail: null, reason: 'the controller does not answer' })).toBe('the controller does not answer');
});
