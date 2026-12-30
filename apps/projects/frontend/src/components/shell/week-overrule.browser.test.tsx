/**
 * The overrule the week's halt offers (F135.2, F135.7): off a phone its badge is a button that opens
 * a popover under it, holding its line and the overrule, so that a stray click on the top bar spends
 * no quota; on a phone the halt's line opens a flyout that holds them (R26). One at a time: under the
 * second limit the allowance, up to its target; at it, run-out. The press closes what held it, and a
 * toast says what the server made of it. That it lifts the halt, on every open page, and a refusal,
 * are tests/shell/quota-overrule.spec.ts's.
 */

import { describe, expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { GoldBar } from '@/components/shell/gold-bar';
import { TopBarFrame } from '@/components/shell/top-bar';
import type { MakeOverrule } from '@/hooks/use-overrule';
import { boxOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { THAT_AFTERNOON, weekHalt } from '@/testing/conditions';
import { mount, newToasts } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';

const goOnTo = (percent: number) => `Work items go on until ${percent}% of the week’s quota is used.`;
const RUN_OUT = 'Work items go on until the week’s quota runs out.';
const weekLine = (percent: number) => new RegExp(`^Work items have been halted at the week’s usage limit since 12:00\\. ${percent}% of the week’s quota is used\\. `);

/** The week's halt at the first limit in the top bar, its overrule the server's as `made` answers it. */
async function topBar(made: MakeOverrule = () => Promise.reject(new Error('An overrule was made'))) {
  stopClock(THAT_AFTERNOON);
  const [onOverrule, toasts] = [vi.fn(made), newToasts()];
  const screen = await mount(
    <>
      <ShellKeys />
      <TopBarFrame conditions={[weekHalt()]} onOverrule={onOverrule} />
    </>,
    { toasts },
  );
  const popover = screen.getByTestId('shell.gold-badges.popover');
  return {
    brand: screen.css('.brand'),
    badge: screen.getByTestId('shell.gold-badges.badge'),
    popover,
    text: popover.getByTestId('shell.gold-line.text'),
    overrule: popover.getByRole('button'),
    onOverrule,
    toasts,
  };
}

describe('The week’s overrule', () => {
  test('opens from the halt’s badge, a button, in a popover under it, never from a click beside it', async () => {
    const { brand, badge, popover, text, overrule } = await topBar();
    await expect.element(badge).toHaveRole('button');
    await expect.element(badge).toHaveTextContent('Halted at the week’s limit since 12:00');
    await expect.element(badge).toHaveAttribute('aria-expanded', 'false');
    await brand.click();
    expect(popover.query()).toBeNull();

    await badge.click();
    await expect.element(badge).toHaveAttribute('aria-expanded', 'true');
    await expect.element(text).toMatchTextContent(weekLine(92));
    await expect.element(overrule).toHaveTextContent('Go on to 97%');
    await expect.element(overrule).toHaveAttribute('title', goOnTo(97));
    // It drops under the badge, left-aligned with it.
    const [own, under] = [badge, popover].map(boxOf);
    expect(under.x).toBeCloseTo(own.x, 0);
    expect(under.y).toBeCloseTo(own.bottom + 8, 0);
    // A button's shape, ruled in the line's text colour.
    expect(getComputedStyle(overrule.element()).borderTopColor).toBe(getComputedStyle(text.element()).color);
  });

  test('lets the held starts go, Pilot’s work: its play gives way to the job’s mark under the mouse', async () => {
    const { badge, text, overrule } = await topBar();
    await badge.click();
    await text.hover();
    const [play, mark] = [overrule.css('.lucide-play'), overrule.css('.job-glyph')];
    await expect.element(play).toBeVisible();
    await expect.element(mark).not.toBeVisible();
    await overrule.hover();
    await expect.element(mark).toBeVisible();
    await expect.element(play).not.toBeVisible();
  });

  test('is not made by Esc, nor by a press outside its popover, which close it', async () => {
    const { brand, badge, popover, onOverrule } = await topBar();
    for (const close of [() => userEvent.keyboard('{Escape}'), () => brand.click()]) {
      await badge.click();
      await expect.element(popover).toBeVisible();
      await close();
      await expect.element(popover).not.toBeInTheDocument();
    }
    expect(onOverrule).not.toHaveBeenCalled();
  });

  test('says the target the server set, which the button on the page may not know yet', async () => {
    const { badge, popover, overrule, onOverrule, toasts } = await topBar((kind) => Promise.resolve({ kind, target: 0.98 }));
    await badge.click();
    await expect.element(overrule).toHaveTextContent('Go on to 97%');
    await overrule.click();
    await expect.element(popover).not.toBeInTheDocument();
    expect(onOverrule.mock.calls).toEqual([['allowance']]);
    await expect.poll(() => toasts.showSuccess.mock.calls).toEqual([[goOnTo(98)]]);
  });

  test('at the second limit runs the quota out, on a phone from the flyout of the halt’s line, which carries none itself', async () => {
    stopClock(THAT_AFTERNOON);
    await page.viewport(390, 844);
    const [onOverrule, toasts] = [vi.fn<MakeOverrule>((kind) => Promise.resolve({ kind, target: null })), newToasts()];
    const screen = await mount(<GoldBar conditions={[weekHalt({ share: 0.98, offer: 'run_out', target: null })]} onOverrule={onOverrule} />, { toasts });
    const line = screen.getByTestId('shell.gold-bar.line');
    const flyout = screen.getByTestId('shell.gold-bar.popover');
    const [text, overrule] = [flyout.getByTestId('shell.gold-line.text'), flyout.getByRole('button')];
    await expect.element(line).toHaveTextContent('Halted at the week’s limit');
    expect(screen.getByTestId('shell.gold-line.overrule').query()).toBeNull();

    await line.click();
    expect(onOverrule).not.toHaveBeenCalled();
    await expect.element(text).toMatchTextContent(weekLine(98));
    await expect.element(overrule).toHaveTextContent('Run it out');
    await expect.element(overrule).toHaveAttribute('title', RUN_OUT);
    expect(getComputedStyle(overrule.element()).borderTopColor).toBe(getComputedStyle(text.element()).color);

    await overrule.click();
    await expect.element(flyout).not.toBeInTheDocument();
    expect(onOverrule.mock.calls).toEqual([['run_out']]);
    await expect.poll(() => toasts.showSuccess.mock.calls).toEqual([[RUN_OUT]]);
  });
});
