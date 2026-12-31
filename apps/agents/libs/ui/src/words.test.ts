/** How the usage and an overrule of its halt read (words.ts), on the ring, in its popover and on the gold bar. */

import { expect, test } from 'vitest';
import { usageLimit } from './testing/usage';
import { asOf, overruleWords, sharePercent, usageLimitName, usageRingLabel } from './words';

test.each([
  [0, '0%'],
  [0.62, '62%'],
  // Half a per cent goes up, where the share is one that a float has under it too.
  [0.905, '91%'],
  [0.904, '90%'],
  // Past the quota it isn't held to it.
  [1.02, '102%'],
])('a share of %d reads %s', (share, text) => {
  expect(sharePercent(share)).toBe(text);
});

test('the ring’s name is its share of the quota, or that there is none', () => {
  expect(usageRingLabel(0.62)).toBe('The week’s usage: 62% of the quota');
  expect(usageRingLabel(null)).toBe('The week’s usage: no figure to show');
});

test('a stale figure’s age is its time, with its date from an earlier day than the viewer’s', () => {
  // 09:20 in Amsterdam, the zone the suite runs in.
  const taken = '2026-10-20T07:20:00Z';
  expect(asOf(taken, new Date('2026-10-20T12:00:00Z').toDateString())).toBe('as of 09:20');
  expect(asOf(taken, new Date('2026-10-21T12:00:00Z').toDateString())).toBe('as of 20 Oct, 09:20');
});

test.each([
  [{}, 'Week, all models'],
  [{ kind: 'week_model', model: 'Heron' }, 'Week, Heron'],
  [{ kind: 'five_hour' }, 'Five hours'],
  [{ kind: 'other', name: 'monthly_all' }, 'monthly_all'],
  [{ kind: 'other', name: 'monthly_scoped', model: 'Heron' }, 'monthly_scoped, Heron'],
  [{ kind: 'other' }, 'Another limit'],
  [{ kind: 'other', model: 'Egret' }, 'Another limit, Egret'],
] as const)('the limit %o is called %s', (limit, name) => {
  expect(usageLimitName(usageLimit(limit))).toBe(name);
});

test('an overrule says on its button how far the work goes on, and what it does as it is made', () => {
  expect(overruleWords('allowance', 0.95)).toEqual({ label: 'Go on to 95%', does: 'Work items go on until 95% of the week’s quota is used.' });
  expect(overruleWords('run_out', null)).toEqual({ label: 'Run it out', does: 'Work items go on until the week’s quota runs out.' });
});
