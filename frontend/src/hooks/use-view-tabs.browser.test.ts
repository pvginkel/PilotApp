/** The dashboard's view tabs as the browser keeps them (use-view-tabs.ts; F161.1), read as the page loads. That a tab opens again at its scroll is tests/dashboard/tabs.spec.ts's, and at its table's tests/dashboard/head.spec.ts's. */

import { expect, test } from 'vitest';
import { loadViewTabs } from '@/lib/browser-state';

test('tabs stored with one scroll each, from before a tab kept its boxes’ apart, open at it: a table’s its table’s, any other’s its main area’s', () => {
  const stored = (id: string, now: string, scroll: number) => ({ id, view: null, opened: now, now, sorts: {}, scroll });
  const { tabs } = loadViewTabs({ tabs: [stored('table', 't=all&by=call&p=table&m=cost.sum', 90), stored('bycall', 't=all&by=call&m=cost.sum', 150)], seen: ['bycall', 'table'] });
  expect(tabs.map(({ id, scroll }) => ({ id, scroll }))).toEqual([
    { id: 'table', scroll: { main: 0, drawer: 0, table: { top: 90, left: 0 } } },
    { id: 'bycall', scroll: { main: 150, drawer: 0, table: { top: 0, left: 0 } } },
  ]);
});
