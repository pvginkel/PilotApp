/**
 * The offer of the browser's notifications (F146.2): across the full width of the top at a browser's
 * first open, while its notifications are off and its permission not refused, off a phone over the top
 * bar and on one over the conditions' bar; Not now puts it away in that browser. What Turn on writes
 * is tests/shell/notifications-offer.spec.ts's, that the profile page's switch puts it away too
 * tests/people/profile.spec.ts's, and that it does not stand at the handle step
 * tests/people/handle-step.spec.ts's.
 */

import { describe, expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { Offer } from '@/components/shell/notifications-offer';
import { PhoneBody } from '@/components/shell/phone-frame';
import { WindowFrame } from '@/components/shell/window-frame';
import type { Condition } from '@/hooks/use-conditions';
import { boxOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { OUTAGE, THAT_AFTERNOON } from '@/testing/conditions';
import { WholeTopBar } from '@/testing/heads';
import { mount } from '@/testing/mount';

type Screen = Awaited<ReturnType<typeof mount>>;

/** A browser whose notifications are off and that has not been asked. */
const FIRST_OPEN = { available: true, on: false, blocked: false };

const partsOf = (screen: Screen) => ({
  offer: screen.getByRole('region', { name: 'Notifications' }),
  turnOn: screen.getByRole('button', { name: 'Turn on' }),
  notNow: screen.getByRole('button', { name: 'Not now' }),
});

describe('The notifications’ offer', () => {
  test('spans the top over the top bar at a first open, offering Turn on and Not now', async () => {
    const onTurnOn = vi.fn();
    const screen = await mount(
      <WindowFrame>
        <div className="screen-stack">
          <Offer {...FIRST_OPEN} onTurnOn={onTurnOn} />
          <WholeTopBar />
        </div>
      </WindowFrame>,
    );
    const { offer, turnOn, notNow } = partsOf(screen);
    await expect.element(offer).toMatchTextContent('Turn on notifications on this device? Pilot tells you here what waits on you in your projects.');
    await expect.element(turnOn).toBeVisible();
    await expect.element(notNow).toBeVisible();
    const box = boxOf(offer);
    expect(box).toMatchObject({ x: 0, y: 0, width: 1280 });
    expect(boxOf(screen.getByTestId('app-shell.topbar')).y).toBeGreaterThanOrEqual(box.height);
    expect(onTurnOn).not.toHaveBeenCalled();
  });

  test('Not now puts it away for good in that browser, and turns nothing on', async () => {
    const onTurnOn = vi.fn();
    const screen = await mount(<Offer {...FIRST_OPEN} onTurnOn={onTurnOn} />);
    const { offer, notNow } = partsOf(screen);
    await notNow.click();
    await expect.element(offer).not.toBeInTheDocument();
    expect(onTurnOn).not.toHaveBeenCalled();
    expect(JSON.parse(localStorage.getItem('pilot')!)).toMatchObject({ notificationsOffered: true });
    // Drawn anew, as another screen's.
    await screen.rerender(<Offer key="again" {...FIRST_OPEN} onTurnOn={onTurnOn} />);
    expect(offer.query()).toBeNull();
  });

  test('shows nowhere the permission is refused', async () => {
    const screen = await mount(<Offer {...FIRST_OPEN} onTurnOn={vi.fn()} />);
    const { offer } = partsOf(screen);
    await expect.element(offer).toBeVisible();
    await screen.rerender(<Offer {...FIRST_OPEN} blocked onTurnOn={vi.fn()} />);
    expect(offer.query()).toBeNull();
  });

  test('on a phone is a bar of its own across the page’s top, over the conditions’ bar and the screen', async () => {
    stopClock(THAT_AFTERNOON);
    await page.viewport(390, 844);
    const phone = (...conditions: Condition[]) => (
      <WindowFrame>
        <div className="screen-stack">
          <PhoneBody offer={<Offer {...FIRST_OPEN} onTurnOn={vi.fn()} />} conditions={conditions} onOverrule={() => Promise.reject(new Error('An overrule was made'))} away={false}>
            <p>The home</p>
          </PhoneBody>
        </div>
      </WindowFrame>
    );
    const screen = await mount(phone(OUTAGE));
    const { offer, notNow } = partsOf(screen);
    const [app, conditions] = [screen.getByTestId('shell.app'), screen.getByTestId('shell.gold-bar')];
    const box = boxOf(offer);
    expect(box).toMatchObject({ x: 0, y: 0, width: 390 });
    expect(boxOf(conditions).y).toBeGreaterThanOrEqual(box.height);
    expect(conditions.element().contains(offer.element())).toBe(false);

    await screen.rerender(phone());
    expect(boxOf(app).y).toBeGreaterThanOrEqual(boxOf(offer).height);
    await notNow.click();
    await expect.element(offer).not.toBeInTheDocument();
    expect(boxOf(app).y).toBe(0);
  });
});
