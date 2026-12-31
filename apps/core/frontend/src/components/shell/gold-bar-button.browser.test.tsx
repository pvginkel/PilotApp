/**
 * The button of a condition (F135.2, F148): off a phone it is in the popover that its badge opens, so that a stray click
 * on the top bar does nothing, on a phone in the flyout of its line. A press goes to the address that came with it, once,
 * as the page's one press that writes, and closes what held it. That the app hears of it, and what the page then says,
 * are tests/shell/gold-bar.spec.ts's.
 */

import { usePress } from 'pilot-ui';
import { boxOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { held } from 'pilot-ui/testing/held';
import { beforeEach, expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { TopBar } from '@/components/shell/bars';
import { GoldBadges, GoldBar } from '@/components/shell/gold-bar';
import type { PressCondition } from '@/hooks/use-condition-press';
import { condition, PILOTS, THAT_AFTERNOON } from '@/testing/conditions';

const FOG = condition({ button: PILOTS });

/** Another button that writes, for as long as the test holds its answer. */
function Other({ write }: { write: () => Promise<void> }) {
  const press = usePress();
  return (
    <button type="button" onClick={() => press.run(write)}>
      Moor
    </button>
  );
}

/** The fog in the top bar, or on a phone, and the other button beside it. */
async function fog({ phone = false, onPress = vi.fn<PressCondition>(() => Promise.resolve()) } = {}) {
  if (phone) await page.viewport(390, 844);
  const write = vi.fn(() => Promise.resolve());
  const gold = { conditions: [FOG], onPress };
  const screen = await render(
    <>
      {phone ? <GoldBar {...gold} /> : <TopBar badges={<GoldBadges {...gold} />} menu={null} />}
      <div style={{ paddingTop: 300 }}>
        <Other write={write} />
      </div>
    </>,
  );
  const pop = screen.getByTestId(phone ? 'shell.gold-bar.popover' : 'shell.gold-badges.popover');
  return {
    brand: screen.getByText('Pilot', { exact: true }),
    badge: screen.getByTestId(phone ? 'shell.gold-bar.line' : 'shell.gold-badges.badge'),
    pop,
    text: pop.getByTestId('shell.gold-line.text'),
    button: pop.getByRole('button'),
    other: screen.getByRole('button', { name: 'Moor' }),
    write,
    onPress,
  };
}

beforeEach(() => stopClock(THAT_AFTERNOON));

test('its badge is a button that opens a popover under it, which holds the button and says what that would do', async () => {
  const { brand, badge, pop, text, button } = await fog();
  await expect.element(badge).toHaveRole('button');
  await expect.element(badge).toHaveAttribute('aria-expanded', 'false');
  await brand.click();
  await expect.element(pop).not.toBeInTheDocument();

  await badge.click();
  await expect.element(badge).toHaveAttribute('aria-expanded', 'true');
  await expect.element(button).toHaveTextContent('Send the pilots out');
  await expect.element(button).toHaveAttribute('title', 'Every ship gets a pilot.');
  // It drops under the badge, left-aligned with it.
  const [own, under] = [badge, pop].map(boxOf);
  expect(under.x).toBeCloseTo(own.x, 0);
  expect(under.y).toBeCloseTo(own.bottom + 8, 0);
  // A button's shape, ruled in the line's text colour.
  expect(getComputedStyle(button.element()).borderTopColor).toBe(getComputedStyle(text.element()).color);
});

test('it has Lucide’s play, which gives way to the job’s mark under the mouse', async () => {
  const { badge, text, button } = await fog();
  await badge.click();
  await text.hover();
  const [play, mark] = [button.css('.lucide-play'), button.css('.job-glyph')];
  await expect.element(play).toBeVisible();
  await expect.element(mark).not.toBeVisible();
  await button.hover();
  await expect.element(mark).toBeVisible();
  await expect.element(play).not.toBeVisible();
});

test('neither Esc nor a press beside the popover presses it, and both close that', async () => {
  const { brand, badge, pop, onPress } = await fog();
  for (const close of [() => userEvent.keyboard('{Escape}'), () => brand.click()]) {
    await badge.click();
    await expect.element(pop).toBeVisible();
    await close();
    await expect.element(pop).not.toBeInTheDocument();
  }
  expect(onPress).not.toHaveBeenCalled();
});

test.each([{ phone: false }, { phone: true }])('a press goes to its address once and closes what held it, and no other press does anything until it is answered, on a phone: $phone', async ({ phone }) => {
  const answered = held();
  const { badge, pop, button, other, write, onPress } = await fog({ phone, onPress: vi.fn(() => answered.promise) });
  await badge.click();
  expect(onPress).not.toHaveBeenCalled();
  await button.click();
  await expect.element(pop).not.toBeInTheDocument();
  expect(onPress.mock.calls).toEqual([['/api/harbour/ui/pilots/3']]);

  await other.click();
  expect(write).not.toHaveBeenCalled();
  await badge.click();
  await button.click();
  expect(onPress).toHaveBeenCalledOnce();
  await expect.element(pop).toBeVisible();

  answered.resolve();
  await button.click();
  await expect.element(pop).not.toBeInTheDocument();
  expect(onPress).toHaveBeenCalledTimes(2);
});

test('while another press waits it does nothing, and its popover stays', async () => {
  const { badge, pop, button, other, write, onPress } = await fog();
  const moored = held();
  write.mockImplementation(() => moored.promise);
  await other.click();
  await badge.click();
  await button.click();
  expect(onPress).not.toHaveBeenCalled();
  await expect.element(pop).toBeVisible();
  moored.resolve();
  await button.click();
  expect(onPress).toHaveBeenCalledOnce();
});
