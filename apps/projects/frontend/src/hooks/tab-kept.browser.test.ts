/**
 * Which tab a phone shows for the one its browser's entry keeps (F98.3, F98.5): the project's own, a
 * draft's Chat being its Timeline, and the Timeline for none, for one it has not and for one no
 * project has any more. That a reload keeps the tab is tests/projects/phone-tabs.spec.ts's.
 */

import { expect, test } from 'vitest';
import { DRAFT_TABS, PROJECT_TABS, tabKept, type PhoneTab } from '@/hooks/use-phone-tab';

test('A project has four tabs, Timeline, Chat, Plan and Documents, and shows the one its entry keeps', () => {
  expect(PROJECT_TABS).toEqual(['timeline', 'chat', 'plan', 'documents']);
  for (const tab of PROJECT_TABS) expect(tabKept(tab, false)).toBe(tab);
  for (const tab of DRAFT_TABS) expect(tabKept(tab, true)).toBe(tab);
});

test.each([
  ['that keeps none', undefined],
  ['kept on the Conversations tab, which the phone no longer has', 'conversations' as PhoneTab],
])('An entry %s shows the Timeline', (_, kept) => {
  expect(tabKept(kept, false)).toBe('timeline');
  expect(tabKept(kept, true)).toBe('timeline');
});
