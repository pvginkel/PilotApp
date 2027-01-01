/**
 * What comes over from today's app's entry in the browser's storage (before-the-shell.ts), once. That the page goes by it
 * from its first frame on is tests/look.spec.ts's.
 */

import { expect, test } from 'vitest';
import { takeWhatWasKept } from '@/exceptions/before-the-shell';

const OWN = 'pilot.shell';
/** As today's app writes its entry, whole. */
const BEFORE = { theme: 'dark', size: 3, project: 'moss', chevrons: { others: true }, listWidth: 320, notificationsOffered: true, subscribedFor: 'ada' };

const own = () => JSON.parse(localStorage.getItem(OWN) ?? 'null') as unknown;

test('the theme, the size and the two on the notifications come over, and today’s app has its entry as it was', () => {
  localStorage.setItem('pilot', JSON.stringify(BEFORE));
  takeWhatWasKept(OWN);
  expect(own()).toEqual({ theme: 'dark', size: 3, notificationsOffered: true, subscribedFor: 'ada' });
  expect(localStorage.getItem('pilot')).toBe(JSON.stringify(BEFORE));
});

test('nothing comes over what the page has of its own', () => {
  localStorage.setItem('pilot', JSON.stringify(BEFORE));
  localStorage.setItem(OWN, JSON.stringify({ theme: 'light' }));
  takeWhatWasKept(OWN);
  expect(own()).toEqual({ theme: 'light' });
});

test.each([
  ['that has never had Pilot open', null],
  ['in which today’s app has none of them any more', { project: 'moss', listWidth: 320 }],
])('a browser %s has no entry of the page’s by it', (_, before) => {
  if (before) localStorage.setItem('pilot', JSON.stringify(before));
  takeWhatWasKept(OWN);
  expect(own()).toBeNull();
});
