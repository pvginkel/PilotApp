/**
 * The words of a refusal and of a failed start in an environment's toasts; the toasts themselves are
 * tests/chats/popup-buttons.spec.ts's, a start's env-buttons.browser.test.tsx's too.
 */

import { expect, test } from 'vitest';
import { causeOf } from '@/hooks/use-env-acts';

test('a refusal gives the controller’s title and its detail', () => {
  const [title, detail] = ['Too many environments', 'The node runs as many as it may.'];
  expect(causeOf({ reason: title, detail })).toBe(`${title} — ${detail}`);
  expect(causeOf({ reason: title, detail: null })).toBe(title);
  expect(causeOf({ reason: null, detail: null })).toBe('Failed');
});

test('a refused start gives the controller’s title and its detail, else the failure’s reason', () => {
  const [title, detail] = ['No environment limit is set', 'The node has no limit of its own.'];
  const failed = { env_id: 'lab-1', state: 'failed', status: null } as const;
  expect(causeOf({ ...failed, title, detail, reason: title })).toBe(`${title} — ${detail}`);
  expect(causeOf({ ...failed, title, detail: null, reason: title })).toBe(title);
  expect(causeOf({ ...failed, title: null, detail: null, reason: 'the controller does not answer' })).toBe('the controller does not answer');
});
