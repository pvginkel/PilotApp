/** What the page makes of its read of who is signed in (auth-state.ts), on the page's first and on a later one. */

import { expect, test } from 'vitest';
import type { components } from '@/lib/api/generated/types';
import { authStateOf } from '@/lib/auth-state';

type SignedIn = components['schemas']['UserInfoResponseSchema.581fb42'];

const ADA: SignedIn = { subject: 'ada', name: 'Ada Example', email: 'ada@example.com', roles: ['editor'], renew_in: 240 };
const failed = (status?: number) => Object.assign(new Error('No answer'), { status });

test('nobody can say before the first answer', () => {
  expect(authStateOf({ data: undefined, error: null })).toEqual({ is: 'unknown' });
});

test('a page that is opened says that its first read failed, and how; an open one stays open', () => {
  for (const status of [500, 502, 503, undefined]) {
    expect(authStateOf({ data: undefined, error: failed(status) })).toEqual({ is: 'failed', status });
    expect(authStateOf({ data: ADA, error: failed(status) })).toEqual({ is: 'signed in' });
  }
});

test('nobody signed in is no failure, on either', () => {
  expect(authStateOf({ data: undefined, error: failed(401) })).toEqual({ is: 'unknown' });
  expect(authStateOf({ data: ADA, error: failed(401) })).toEqual({ is: 'signed in' });
});

test('an account without the role has no access, on an open page too', () => {
  expect(authStateOf({ data: undefined, error: failed(403) })).toEqual({ is: 'without the role' });
  expect(authStateOf({ data: ADA, error: failed(403) })).toEqual({ is: 'without the role' });
});
