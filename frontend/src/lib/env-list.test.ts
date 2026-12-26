/** The Environments popup's two lists and the head's words on them (F177.3); the popup is components/chats/chat-screen-popup.browser.test.tsx's. */

import { expect, test } from 'vitest';
import { environmentList } from '@/lib/env-list';
import type { FleetEnvironment } from '@/lib/fleet';
import { environment } from '@/testing/fleet';

const OUTDATED: FleetEnvironment['issues'] = [{ severity: 'warning', title: 'Its worker is outdated', detail: null, time: null }];

test('the default list is all but the cleanly stopped and the cleanly managed, the hidden list exactly those, its description counting them', () => {
  const fleet = [
    environment('cleanly-stopped', { status: 'stopped' }),
    environment('stopped-managed', { status: 'stopped', managed_by: 'pilot' }),
    environment('running-managed', { managed_by: 'pilot' }),
    environment('running'),
    environment('managed-in-error', { status: 'error', managed_by: 'pilot' }),
    environment('stopped-warned', { status: 'stopped', issues: OUTDATED }),
    environment('stopped-recovery', { status: 'stopped', mode: 'recovery' }),
    environment('managed-warned', { managed_by: 'pilot', issues: OUTDATED }),
  ];
  const listed = (hiddenShown: boolean) => {
    const { rows, ...head } = environmentList(fleet, hiddenShown);
    return { ids: rows.map((row) => row.env_id), ...head };
  };

  expect(listed(false)).toEqual({
    ids: ['managed-in-error', 'managed-warned', 'running', 'stopped-recovery', 'stopped-warned'],
    // A stopped managed one counted once, as managed.
    description: '1 stopped · 2 managed',
    anyHidden: true,
  });
  expect(listed(true)).toEqual({ ids: ['cleanly-stopped', 'running-managed', 'stopped-managed'], description: 'hidden', anyHidden: true });
});

test('with nothing to hide the default list has no description', () => {
  expect(environmentList([environment('running')], false)).toMatchObject({ description: null, anyHidden: false });
});
