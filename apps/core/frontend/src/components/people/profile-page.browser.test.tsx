/**
 * What the profile page shows (profile-page.tsx; F134): the person and their handle, not editable (F137), the alarms
 * switch (F142.1) and the two for Enter, whose own test is src/exceptions/enter.browser.test.tsx; and on a phone the
 * arrow back where a head's stands. That it reads the person from Core, what a turned switch leaves there and where the
 * arrow leads are tests/people/profile.spec.ts's.
 */

import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { held } from 'pilot-ui/testing/held';
import { expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { ProfilePage } from '@/components/people/profile-page';
import { BackBar } from '@/components/shell/bars';
import { WindowFrame } from '@/components/shell/window-frame';
import { isPerson, type KnownPerson } from '@/hooks/use-self';
import { person } from '@/testing/people';

const known = (over: Partial<KnownPerson> = {}): KnownPerson => {
  const who = person(over);
  if (!isPerson(who)) throw new Error('This person has no handle');
  return who;
};

/** The page as the shell has it, under an arrow back where it is a phone's. */
async function profileOf(who = known(), { phone = false, onTurnAlarms = vi.fn(() => Promise.resolve()) } = {}) {
  if (phone) await page.viewport(390, 844);
  const onBack = vi.fn();
  const screen = await render(
    <WindowFrame>
      <main className="screen">
        <div className="own-screen">
          {phone && <BackBar onBack={onBack} />}
          <ProfilePage person={who} onTurnAlarms={onTurnAlarms} />
        </div>
      </main>
    </WindowFrame>,
  );
  return { root: screen.getByTestId('profile'), back: screen.getByTestId('shell.back'), part: (name: string) => screen.getByTestId(`profile.${name}`), onTurnAlarms, onBack };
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

test('it has the handle, the alarms and Enter in the two chats, and no row for what it hasn’t', async () => {
  const { root } = await profileOf();
  expect(textsOf(root.css('dt'))).toEqual(['Handle', 'Alarms', 'Enter in the chat of a project or a draft', 'Enter in Chat']);
  await expect.element(root.getByRole('switch')).toHaveLength(3);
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
