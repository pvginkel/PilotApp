/**
 * What the profile page shows (profile-page.tsx; F134): the person and their handle, not editable (F137), then its
 * switches, this browser's notifications (F146.1), the alarms (F142.1), *Join projects started on my behalf* (F134.2) and
 * the two for Enter, whose own test is src/exceptions/enter.browser.test.tsx, each over what it does; and on a phone the
 * arrow back where a head's stands. That it reads the person from Core, what a turned switch leaves there and where the
 * arrow leads are tests/people/profile.spec.ts's. What the two switches of today's app's leave there is its browser suite's.
 */

import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { held } from 'pilot-ui/testing/held';
import { expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { cleanup, render } from 'vitest-browser-react';
import { ProfilePage } from '@/components/people/profile-page';
import { BackBar } from '@/components/shell/bars';
import { WindowFrame } from '@/components/shell/window-frame';
import type { DeviceNotifications } from '@/exceptions/device-notifications';
import type { JoinCalls } from '@/exceptions/use-join-calls';
import { isPerson, type KnownPerson } from '@/hooks/use-self';
import { person } from '@/testing/people';

const known = (over: Partial<KnownPerson> = {}): KnownPerson => {
  const who = person(over);
  if (!isPerson(who)) throw new Error('This person has no handle');
  return who;
};

/** A browser whose notifications are off, and can be turned on. */
const device = (over: Partial<DeviceNotifications> = {}): DeviceNotifications => ({
  unavailable: null,
  on: false,
  blocked: false,
  busy: false,
  turnOn: vi.fn(),
  turnOff: vi.fn(),
  ...over,
});

const joining = (over: Partial<JoinCalls> = {}): JoinCalls => ({ on: true, onTurn: vi.fn(() => Promise.resolve()), ...over });

/** The page as the shell has it, under an arrow back where it is a phone's. */
async function profileOf(who = known(), { phone = false, onTurnAlarms = vi.fn(() => Promise.resolve()), browser = device(), joinCalls = joining() } = {}) {
  if (phone) await page.viewport(390, 844);
  const onBack = vi.fn();
  const own = (joins: JoinCalls) => (
    <WindowFrame>
      <main className="screen">
        <div className="own-screen">
          {phone && <BackBar onBack={onBack} />}
          <ProfilePage person={who} onTurnAlarms={onTurnAlarms} device={browser} joinCalls={joins} />
        </div>
      </main>
    </WindowFrame>
  );
  const screen = await render(own(joinCalls));
  return {
    root: screen.getByTestId('profile'),
    back: screen.getByTestId('shell.back'),
    part: (name: string) => screen.getByTestId(`profile.${name}`),
    joins: (now: JoinCalls) => screen.rerender(own(now)),
    onTurnAlarms,
    onBack,
  };
}

test('it shows the person and their handle, and nothing on it is typed into', async () => {
  const { root, part } = await profileOf(known({ name: 'Ada Example', initials: 'AE', avatar_slot: 3, handle: 'ada' }));
  await expect.element(root.getByRole('heading')).toHaveTextContent('Profile');
  await expect.element(part('name')).toHaveTextContent('Ada Example');
  await expect.element(root.css('.avatar')).toHaveTextContent('AE');
  await expect.element(root.css('.avatar')).toHaveAttribute('data-colour', '3');
  await expect.element(part('handle')).toHaveTextContent('ada');
  expect(root.css('input, textarea, select, [contenteditable]').elements()).toEqual([]);
});

test('it has the handle, this browser’s notifications, the alarms, the projects that the person joins, and Enter in the two chats', async () => {
  const { root } = await profileOf();
  expect(textsOf(root.css('dt'))).toEqual(['Handle', 'Notifications', 'Alarms', 'Projects', 'Enter in the chat of a project or a draft', 'Enter in Chat']);
  await expect.element(root.getByRole('switch')).toHaveLength(5);
});

test.each([
  ['off', {}, { checked: 'false', enabled: true }, 'A notification on this device of what waits on you in your projects, and of the alarms.'],
  ['on', { on: true }, { checked: 'true', enabled: true }, 'A notification on this device of what waits on you in your projects, and of the alarms.'],
  ['not read yet', { on: null }, { checked: 'false', enabled: false }, 'A notification on this device of what waits on you in your projects, and of the alarms.'],
  ['being turned', { busy: true }, { checked: 'false', enabled: false }, 'A notification on this device of what waits on you in your projects, and of the alarms.'],
  ['blocked by the browser', { blocked: true }, { checked: 'false', enabled: true }, 'This browser blocks Pilot’s notifications: its site settings for Pilot unblock them.'],
  ['sent by no such deployment', { unavailable: 'no-key' }, { checked: 'false', enabled: false }, 'This deployment of Pilot sends no notifications.'],
  ['nothing that the browser can show', { unavailable: 'unsupported' }, { checked: 'false', enabled: false }, 'This browser cannot show Pilot’s notifications.'],
] as [string, Partial<DeviceNotifications>, { checked: string; enabled: boolean }, string][])(
  'its notifications switch says so where they are %s',
  async (_, over, { checked, enabled }, note) => {
    const { part } = await profileOf(known(), { browser: device(over) });
    const own = part('device');
    await expect.element(own).toHaveAccessibleName('Notify me on this device');
    await expect.element(own).toHaveAttribute('aria-checked', checked);
    expect((own.element() as HTMLButtonElement).disabled).toBe(!enabled);
    await expect.element(part('device.note')).toHaveTextContent(note);
  },
);

test('a press on the notifications switch turns them on where they are off, and off where they are on', async () => {
  const [off, on] = [device(), device({ on: true })];
  await (await profileOf(known(), { browser: off })).part('device').click();
  expect([off.turnOn, off.turnOff].map((turn) => vi.mocked(turn).mock.calls)).toEqual([[[]], []]);
  await cleanup();
  await (await profileOf(known(), { browser: on })).part('device').click();
  expect([on.turnOn, on.turnOff].map((turn) => vi.mocked(turn).mock.calls)).toEqual([[], [[]]]);
});

test('its switch for joining, under the alarms switch, says whose projects it joins, and a press turns it, once until it is read again', async () => {
  const turned = held();
  const joinCalls = joining({ onTurn: vi.fn(() => turned.promise) });
  const { part } = await profileOf(known(), { joinCalls });
  const own = part('join-calls');
  await expect.element(own).toHaveAttribute('role', 'switch');
  await expect.element(own).toHaveAccessibleName('Join projects started on my behalf');
  await expect.element(own).toHaveAttribute('aria-checked', 'true');
  await expect.element(part('join-calls.note')).toHaveTextContent(
    'A member, from its start, of every project a session outside Pilot starts here. Off, only of one started for you by name.',
  );
  await own.click();
  await own.click();
  expect(vi.mocked(joinCalls.onTurn).mock.calls).toEqual([[false]]);
  turned.resolve();
});

test('the page stands before the switch for joining is read, whose place is empty then: once it is read it says how it stands, and nothing has moved', async () => {
  const { root, part, joins } = await profileOf(known({ handle: 'ada' }), { joinCalls: joining({ on: null }) });
  const own = part('join-calls');
  const note = part('join-calls.note');
  await expect.element(part('handle')).toHaveTextContent('ada');
  await expect.element(part('alarms')).toBeVisible();
  await expect.element(note).toBeVisible();
  await expect.element(own).not.toBeVisible();
  expect(root.getByRole('switch').elements()).toHaveLength(4);
  const place = () => [own, note].map((each) => each.element().getBoundingClientRect().toJSON());
  const before = place();

  await joins(joining({ on: false }));

  await expect.element(own).toBeVisible();
  await expect.element(own).toHaveAttribute('aria-checked', 'false');
  expect(place()).toEqual(before);
});

test.each([true, false])('its alarms switch stands as the person has it, %s, and names the outage and the week’s limit', async (alarms) => {
  const { part } = await profileOf(known({ alarms }));
  const own = part('alarms');
  await expect.element(own).toHaveAttribute('role', 'switch');
  await expect.element(own).toHaveAccessibleName('Send me alarms');
  await expect.element(own).toHaveAttribute('aria-checked', String(alarms));
  await expect.element(own).toBeEnabled();
  await expect.element(part('alarms.note')).toHaveTextContent(
    'A notification while Pilot cannot reach KubeCoder for five minutes, or while the week’s usage limit halts the work, on every device whose notifications are on.',
  );
});

test('a press on the alarms switch turns it, once until the person is read again', async () => {
  const turned = held();
  const { part, onTurnAlarms } = await profileOf(known({ alarms: true }), { onTurnAlarms: vi.fn(() => turned.promise) });
  await part('alarms').click();
  await part('alarms').click();
  expect(onTurnAlarms.mock.calls).toEqual([[false]]);
  turned.resolve();
  await turned.promise;
  await part('alarms').click();
  expect(onTurnAlarms).toHaveBeenCalledTimes(2);
});

test('longer than the window, it scrolls by a bar that is drawn over its edge, the browser’s own hidden and no room kept for it', async () => {
  await page.viewport(1280, 400);
  const { root, part } = await profileOf();
  const pane = root.element() as HTMLElement;
  await expect.element(part('scrollbar')).toBeVisible();
  expect([getComputedStyle(pane).scrollbarWidth, pane.offsetWidth - pane.clientWidth]).toEqual(['none', 0]);

  const thumb = () => boxOf(part('scrollbar.thumb'));
  await expect.poll(() => thumb().top).toBeCloseTo(boxOf(root).top, 0);
  pane.scrollTop = pane.scrollHeight;
  await expect.poll(() => thumb().bottom).toBeCloseTo(boxOf(root).bottom, 0);
});

test('the arrow back stands alone on a phone where a head’s does, the page under it over the rest of the window', async () => {
  const { root, back, onBack } = await profileOf(known(), { phone: true });
  await expect.element(back).toHaveAccessibleName('Back');
  const [arrow, own] = [boxOf(back), boxOf(root)];
  const ZOOM = 32 / 30;
  expect([arrow.x, arrow.y, arrow.width, arrow.height].map(Math.round)).toEqual([8, 8, 36, 36].map((length) => Math.round(length * ZOOM)));
  expect(own.x).toBe(0);
  expect(own.width).toBe(390);
  expect(own.y).toBeCloseTo(52 * ZOOM, 0);
  expect(own.bottom).toBeCloseTo(844, 0);
  await back.click();
  expect(onBack).toHaveBeenCalledOnce();
});
