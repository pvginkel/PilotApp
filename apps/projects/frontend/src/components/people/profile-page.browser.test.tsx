/**
 * What the profile page shows (profile-page.tsx; F134): the person and their handle, not editable
 * (F137), then its three switches, this browser's notifications (F146.1), the alarms (F142.1) and
 * *Join projects started on my behalf* (F134.2), each over what it does.
 */

import { expect, test, vi } from 'vitest';
import { ProfilePage } from '@/components/people/profile-page';
import type { DeviceNotifications } from '@/hooks/use-device-notifications';
import { mount } from '@/testing/mount';
import { person } from '@/testing/people';

/** A browser that blocks Pilot's notifications. */
const BLOCKED: DeviceNotifications = { unavailable: null, on: false, blocked: true, busy: false, turnOn: vi.fn(), turnOff: vi.fn() };

/** The page of the person by its parts, in a browser that blocks Pilot's notifications, the switch for joining as `joinCalls` has it. */
async function profileOf(who = person(), joinCalls: boolean | null = true) {
  const page = (joins: boolean | null) => <ProfilePage person={who} device={BLOCKED} onTurnAlarms={vi.fn()} joinCalls={joins} onTurnJoinCalls={vi.fn()} />;
  const screen = await mount(page(joinCalls));
  const root = screen.getByTestId('profile');
  return { root, part: (name: string) => screen.getByTestId(`profile.${name}`), joins: (now: boolean) => screen.rerender(page(now)) };
}

test('it shows the person and their handle, and nothing on it is typed into', async () => {
  const { root, part } = await profileOf(person({ name: 'Ada Example', initials: 'AE', avatar_slot: 3, handle: 'ada' }));
  await expect.element(root.getByRole('heading')).toHaveTextContent('Profile');
  await expect.element(part('name')).toHaveTextContent('Ada Example');
  await expect.element(root.css('.avatar')).toHaveTextContent('AE');
  await expect.element(root.css('.avatar')).toHaveAttribute('data-colour', '3');
  await expect.element(part('handle')).toHaveTextContent('ada');
  expect(root.css('input, textarea, select, [contenteditable]').elements()).toEqual([]);
});

test('its notifications switch says so in a browser that blocks Pilot’s notifications', async () => {
  const { part } = await profileOf();
  await expect.element(part('device')).toHaveAttribute('aria-checked', 'false');
  await expect.element(part('device.note')).toHaveTextContent('This browser blocks Pilot’s notifications: its site settings for Pilot unblock them.');
});

test('its alarms switch is on for a person whose alarms are, whatever this browser’s notifications, and names the outage and the week’s limit', async () => {
  const { part } = await profileOf(person({ alarms: true }));
  const alarms = part('alarms');
  await expect.element(alarms).toHaveAttribute('role', 'switch');
  await expect.element(alarms).toHaveAccessibleName('Send me alarms');
  await expect.element(alarms).toHaveAttribute('aria-checked', 'true');
  await expect.element(alarms).toBeEnabled();
  await expect.element(part('alarms.note')).toHaveTextContent(
    'A notification while Pilot cannot reach KubeCoder for five minutes, or while the week’s usage limit halts the work, on every device whose notifications are on.',
  );
});

test('its third switch, under the alarms switch, joins projects started on the person’s behalf, on for one whose switch is, and says whose projects it joins', async () => {
  const { root, part } = await profileOf(person(), true);
  const switches = root.getByRole('switch');
  await expect.element(switches).toHaveLength(3);
  await expect.element(switches.nth(1)).toHaveAccessibleName('Send me alarms');
  await expect.element(switches.nth(2)).toHaveAccessibleName('Join projects started on my behalf');
  const joinCalls = part('join-calls');
  await expect.element(joinCalls).toHaveAttribute('role', 'switch');
  await expect.element(joinCalls).toHaveAttribute('aria-checked', 'true');
  await expect.element(joinCalls).toBeEnabled();
  await expect.element(part('join-calls.note')).toHaveTextContent(
    'A member, from its start, of every project a session outside Pilot starts here. Off, only of one started for you by name.',
  );
});

test('the page stands before the third switch is read, whose place is empty then: once it is read it says how it stands, and nothing has moved', async () => {
  const { root, part, joins } = await profileOf(person({ handle: 'ada' }), null);
  const joinCalls = part('join-calls');
  const note = part('join-calls.note');
  await expect.element(part('handle')).toHaveTextContent('ada');
  await expect.element(part('alarms')).toBeVisible();
  await expect.element(note).toBeVisible();
  await expect.element(joinCalls).not.toBeVisible();
  expect(root.getByRole('switch').elements()).toHaveLength(2);
  const place = () => [joinCalls, note].map((each) => each.element().getBoundingClientRect().toJSON());
  const before = place();

  await joins(false);

  await expect.element(joinCalls).toBeVisible();
  await expect.element(joinCalls).toHaveAttribute('aria-checked', 'false');
  expect(place()).toEqual(before);
});
