/**
 * The words of a value of the By's or the color's on the dashboard (F160.11), with no page: its label,
 * a sitting's the moment it began, a kind of token's its code in words, any other its key. The
 * dashboard's other words are held beside their modules, in src/lib/dashboard/. No browser, no backend
 * and no test suite lock: the module is pure.
 */

import { expect, test } from '@playwright/test';
import { valueName } from '@/lib/dashboard/describe';

test('a value reads its label, a sitting, which has none, the moment it began in the zone, a kind of token, which has none, its code in words, and any other its key', () => {
  const year = new Date().getFullYear() === 2026 ? '' : ' 2026';
  const named = (dimension: string, key: string | number | null, label: string | null = null) => valueName(dimension, { key, label }, 'Europe/Amsterdam');
  expect(named('sitting', '2026-10-30T09:46:10Z')).toBe(`30 Oct${year} 10:46`);
  expect(named('sitting', null, '(No sitting)')).toBe('(No sitting)');
  expect(['input', 'cache_write', 'cache_read', 'output'].map((kind) => named('token_kind', kind))).toEqual(['Input', 'Cache write', 'Cache read', 'Output']);
  expect(named('model', 'opus')).toBe('opus');
  expect(named('model', 'opus', 'Opus')).toBe('Opus');
});
