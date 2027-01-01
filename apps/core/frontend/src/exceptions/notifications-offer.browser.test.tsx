/**
 * The offer of this browser's notifications (F146.2): across the full width of the page's top at a browser's first open,
 * while its notifications are off and its permission not refused, off a phone over the top bar and on one over the gold
 * bar's lines; Not now puts it away in that browser. What Turn on writes, and that the profile page's switch puts it away
 * too, needs today's app, in whose browser suite that is.
 */

import { boxOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { describe, expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { HomeHead, TopBar } from '@/components/shell/bars';
import { GoldBar } from '@/components/shell/gold-bar';
import { WindowFrame } from '@/components/shell/window-frame';
import { OFFERED } from '@/exceptions/device-notifications';
import { Offer } from '@/exceptions/notifications-offer';
import type { Condition } from '@/lib/conditions';
import { THEME } from '@/lib/look';
import { OUTAGE } from '@/testing/conditions';

type Screen = Awaited<ReturnType<typeof render>>;

/** A browser whose notifications are off and that has not been asked. */
const FIRST_OPEN = { available: true, on: false, blocked: false };

const avatar = <span className="avatar">AE</span>;

/** As a browser at its first open: what was answered in it stays for the page's life. */
const offered = async (drawn: React.ReactElement) => {
  OFFERED.keep(false);
  const screen = await render(drawn);
  return { screen, ...partsOf(screen) };
};

const partsOf = (screen: Screen) => ({
  offer: screen.getByRole('region', { name: 'Notifications' }),
  turnOn: screen.getByRole('button', { name: 'Turn on' }),
  notNow: screen.getByRole('button', { name: 'Not now' }),
});

describe('The offer of the browser’s notifications', () => {
  test('spans the top over the top bar at a first open, offering Turn on and Not now', async () => {
    const onTurnOn = vi.fn();
    const { screen, offer, turnOn, notNow } = await offered(
      <WindowFrame>
        <div className="own-part">
          <Offer {...FIRST_OPEN} onTurnOn={onTurnOn} />
          <TopBar menu={avatar} />
        </div>
      </WindowFrame>,
    );
    await expect.element(offer).toMatchTextContent('Turn on notifications on this device? Pilot tells you here what waits on you in your projects.');
    await expect.element(turnOn).toBeVisible();
    await expect.element(notNow).toBeVisible();
    const [box, bar] = [offer, screen.getByTestId('app-shell.topbar')].map(boxOf);
    expect(box).toMatchObject({ x: 0, y: 0, width: 1280 });
    expect([bar.y, bar.height]).toEqual([box.height, 56]);
    expect(onTurnOn).not.toHaveBeenCalled();

    for (const theme of ['light', 'dark'] as const) {
      THEME.keep(theme);
      await expect.element(offer.css('.gold-line')).toHaveStyle({
        backgroundColor: cssColour('hsl(var(--gold))'),
        borderBottom: `1px solid ${cssColour('hsl(var(--gold-edge))')}`,
      });
    }
  });

  test('Turn on turns them on and puts the offer away for good in that browser', async () => {
    const onTurnOn = vi.fn();
    const { offer, turnOn } = await offered(<Offer {...FIRST_OPEN} onTurnOn={onTurnOn} />);
    await turnOn.click();
    await expect.element(offer).not.toBeInTheDocument();
    expect(onTurnOn).toHaveBeenCalledOnce();
    expect(JSON.parse(localStorage.getItem('pilot.shell')!)).toMatchObject({ notificationsOffered: true });
  });

  test('Not now puts it away for good in that browser, and turns nothing on', async () => {
    const onTurnOn = vi.fn();
    const { screen, offer, notNow } = await offered(<Offer {...FIRST_OPEN} onTurnOn={onTurnOn} />);
    await notNow.click();
    await expect.element(offer).not.toBeInTheDocument();
    expect(onTurnOn).not.toHaveBeenCalled();
    expect(JSON.parse(localStorage.getItem('pilot.shell')!)).toMatchObject({ notificationsOffered: true });
    // Drawn anew, as with another screen.
    await screen.rerender(<Offer key="again" {...FIRST_OPEN} onTurnOn={onTurnOn} />);
    expect(offer.query()).toBeNull();
  });

  test.each([
    ['the permission is refused', { blocked: true }],
    ['they are on', { on: true }],
    ['nobody knows yet whether they are', { on: null }],
    ['none can reach the browser', { available: false }],
  ])('shows nowhere where %s', async (_, over) => {
    const { screen, offer } = await offered(<Offer {...FIRST_OPEN} onTurnOn={vi.fn()} />);
    await expect.element(offer).toBeVisible();
    await screen.rerender(<Offer {...FIRST_OPEN} {...over} onTurnOn={vi.fn()} />);
    expect(offer.query()).toBeNull();
  });

  test('on a phone is a line of its own across the page’s top, over the gold bar’s, the home’s head and the screen', async () => {
    await page.viewport(390, 844);
    const phone = (...conditions: Condition[]) => (
      <WindowFrame>
        <div className="own-part">
          <Offer {...FIRST_OPEN} onTurnOn={vi.fn()} />
          <GoldBar conditions={conditions} onPress={() => Promise.reject(new Error('A button was pressed'))} />
          <HomeHead menu={avatar} />
        </div>
        <main className="screen">The home</main>
      </WindowFrame>
    );
    const { screen, offer, notNow } = await offered(phone(OUTAGE));
    const [bar, head, home] = [screen.getByTestId('shell.gold-bar'), screen.getByTestId('shell.home-head'), screen.getByRole('main')];
    const box = boxOf(offer);
    expect(box).toMatchObject({ x: 0, y: 0, width: 390 });
    expect(boxOf(bar).y).toBeCloseTo(box.height, 1);
    expect(boxOf(head).y).toBeCloseTo(boxOf(bar).bottom, 1);
    expect(boxOf(home).bottom).toBeCloseTo(844, 1);

    await screen.rerender(phone());
    await expect.poll(() => boxOf(head).y).toBeCloseTo(box.height, 1);
    await notNow.click();
    await expect.element(offer).not.toBeInTheDocument();
    expect(boxOf(head).y).toBe(0);
  });
});
