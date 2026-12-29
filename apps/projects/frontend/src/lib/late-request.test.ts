/** Which requests tell that the connection has gone slow (late-request.ts; F149). */

import { expect, test } from 'vitest';
import type { paths } from '@/lib/api/generated/types';
import { tellsSpeed } from '@/lib/late-request';

// Typed by the API's own, since the module compares an address and asks none: one that moved would be seen nowhere.
const TELLING = ['/api/projects/ui/projects', '/api/projects/ui/people/self/app-pages'] satisfies (keyof paths)[];
const DASHBOARDS = ['/api/projects/ui/dashboard/values', '/api/projects/ui/dashboard/rows'] satisfies (keyof paths)[];

test('a request tells the connection’s speed, but the analysis dashboard’s, whose reads run up to its engine’s timeout', () => {
  const told = (path: string) => tellsSpeed(`https://pilot.example${path}?view=t%3Dall`);
  expect(TELLING.filter(told)).toEqual(TELLING);
  expect(DASHBOARDS.filter(told)).toEqual([]);
});
