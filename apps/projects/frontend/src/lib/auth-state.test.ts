/** What the page makes of its read of who is signed in (auth-state.ts), on the page's first and on a later one. */

import { expect, test } from 'vitest';
import type { components } from '@/lib/api/generated/core-types';
import { authStateOf } from '@/lib/auth-state';

type Self = components['schemas']['UserInfoResponseSchema.581fb42'];

const ADA: Self = { subject: 'ada', name: 'Ada Example', email: 'ada@example.com', roles: ['editor'], renew_in: 240 };
const failed = (status?: number) => Object.assign(new Error('No answer'), { status });

test('an open page stays open where a later read of who is signed in alone fails', () => {
  for (const status of [500, 502, 503, undefined]) {
    const { user, isAuthenticated, isForbidden, error } = authStateOf({ data: ADA, error: failed(status), isLoading: false });
    expect({ name: user?.name, isAuthenticated, isForbidden, error }).toEqual({ name: 'Ada Example', isAuthenticated: true, isForbidden: false, error: null });
  }
});

test('a page that is opened says that its first read failed', () => {
  const error = failed(503);
  expect(authStateOf({ data: undefined, error, isLoading: false })).toMatchObject({ user: null, isAuthenticated: false, isUnauthenticated: false, error });
});

test('nobody signed in is no failure, on either', () => {
  const error = failed(401);
  expect(authStateOf({ data: undefined, error, isLoading: false })).toMatchObject({ isAuthenticated: false, isUnauthenticated: true, error: null });
  expect(authStateOf({ data: ADA, error, isLoading: false })).toMatchObject({ isAuthenticated: true, error: null });
});

test('an account without the role has no access, on an open page too', () => {
  const error = failed(403);
  expect(authStateOf({ data: undefined, error, isLoading: false })).toMatchObject({ isForbidden: true, error: null });
  expect(authStateOf({ data: ADA, error, isLoading: false })).toMatchObject({ isForbidden: true, error: null });
});
