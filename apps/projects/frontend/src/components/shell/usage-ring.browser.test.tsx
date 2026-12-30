/**
 * The usage ring (F196): the week's share of the subscription's quota, right before the avatar in the
 * top bar and in a phone's home's head. White, amber from 75% and red from 90%, its filled part
 * outlined, its share its accessible name and no figure on it, empty while there is no share to show;
 * a notch where the work will next stop. In the top bar the gold bar's badges give way before it. Its
 * popover is usage-popover.browser.test.tsx's; that it moves with each poll and each overrule, on
 * every open page, tests/shell/usage-ring.spec.ts's.
 */

import { describe, expect, test } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { useNarrow } from '@/hooks/use-narrow';
import type { Usage } from '@/hooks/use-usage';
import { boxOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { computedColour, cssColour } from 'pilot-ui/testing/colours';
import { FIVE_HOUR_HALT, OUTAGE, THAT_AFTERNOON, weekHalt } from '@/testing/conditions';
import { usageOf, WholeHomeHead, WholeTopBar } from '@/testing/heads';
import { mount } from '@/testing/mount';

/** A phone's zoom until a step is picked, 107 %. */
const ZOOM = 32 / 30;
/** The ring's size, and its distance from the avatar, in the page's pixels. */
const SIZE = 30.7;
const GAP = 10;
const EMPTY = 'The week’s usage: no figure to show';
const named = (percent: number) => `The week’s usage: ${percent}% of the quota`;

/** The ring's colours: under 75%, from there and from 90%. */
const WHITE = '#fff';
const AMBER = 'hsl(36 95% 66%)';
const RED = 'hsl(359 92% 67%)';

/** The four conditions that hold work, all at once. */
const EVERY_CONDITION = [OUTAGE, { ...OUTAGE, code: 'store_update' as const }, weekHalt(), FIVE_HOUR_HALT];

/** The top bar as the window has it, the drawer's toggle in it at the narrow width. */
function Bar({ usage, conditions = [] }: { usage: Usage; conditions?: typeof EVERY_CONDITION }) {
  const drawer = { open: false, toggle: () => undefined };
  return <WholeTopBar usage={usage} conditions={conditions} drawer={useNarrow() ? drawer : null} />;
}

type Screen = Awaited<ReturnType<typeof mount>>;

/** The ring drawn on a screen, by its parts. */
const ringOf = (screen: Screen) => {
  const ring = screen.getByTestId('shell.usage');
  return {
    ring,
    track: ring.css('.track'),
    arc: ring.getByTestId('shell.usage.arc'),
    edge: ring.css('.edge'),
    notch: ring.getByTestId('shell.usage.notch'),
    avatar: screen.getByTestId('app-shell.topbar.user'),
  };
};

const strokeOf = (part: Locator) => getComputedStyle(part.element()).stroke;

/** How much of the ring is filled, in per cent, as it is drawn. */
const filled = (arc: Locator) => parseFloat(arc.element().getAttribute('stroke-dasharray')!);

/** Where the notch stands on the ring, in per cent of the way round from its top, as it is drawn. */
function notchAt(notch: Locator): number {
  const [x, y] = /L([\d.]+) ([\d.]+)$/.exec(notch.element().getAttribute('d')!)!.slice(1).map(Number);
  const turn = Math.atan2(y - 18, x - 18) / (2 * Math.PI);
  return Math.round(((turn + 1) % 1) * 100);
}

describe('The usage ring', () => {
  test('takes amber from 75% and red from 90%, its filled part outlined in its colour a quarter black, its share its name and no figure on it', async () => {
    const screen = await mount(<Bar usage={usageOf()} />);
    const { ring, arc, edge } = ringOf(screen);
    for (const [share, colour] of [
      [0.74, WHITE],
      [0.75, AMBER],
      [0.89, AMBER],
      [0.9, RED],
    ] as const) {
      await screen.rerender(<Bar usage={usageOf({ share })} />);
      await expect.element(ring).toHaveAccessibleName(named(Math.round(share * 100)));
      expect(ring.element().textContent).toBe('');
      await expect.element(ring).not.toHaveAttribute('title');
      expect(strokeOf(arc)).toBe(cssColour(colour));
      const [fill, outline] = [arc, edge].map((part) => computedColour(strokeOf(part)));
      for (const [channel, value] of outline.entries()) expect(Math.abs(value - fill[channel] * 0.75)).toBeLessThanOrEqual(1);
      expect(filled(arc)).toBeCloseTo(share * 100, 5);
    }
  });

  test('has its notch where the work next stops, though the share stands, and none where it stops nowhere', async () => {
    const screen = await mount(<Bar usage={usageOf({ share: 0.9, stops_at: 0.9 })} />);
    const { ring, notch } = ringOf(screen);
    expect(notchAt(notch)).toBe(90);
    await screen.rerender(<Bar usage={usageOf({ share: 0.9, stops_at: 0.95 })} />);
    expect(notchAt(notch)).toBe(95);
    await screen.rerender(<Bar usage={usageOf({ share: 0.9, stops_at: null })} />);
    expect(notch.query()).toBeNull();
    await expect.element(ring).toHaveAccessibleName(named(90));
  });

  test('is empty while there is no share to show, its name saying so', async () => {
    const screen = await mount(<Bar usage={usageOf({ share: 0.8 })} />);
    const { ring, track, arc, edge } = ringOf(screen);
    await expect.element(ring).toHaveAccessibleName(named(80));
    await expect.element(arc).toBeInTheDocument();
    await expect.element(edge).toBeInTheDocument();

    await screen.rerender(<Bar usage={usageOf({ share: null })} />);
    await expect.element(ring).toHaveAccessibleName(EMPTY);
    expect(arc.query()).toBeNull();
    expect(edge.query()).toBeNull();
    await expect.element(track).toBeVisible();
  });

  test('stands right before the avatar on every screen, at the desk’s and the narrow width, with every gold badge up, which give way before it', async () => {
    stopClock(THAT_AFTERNOON);
    const screen = await mount(<Bar usage={usageOf({ share: 0.92 })} conditions={EVERY_CONDITION} />);
    const { ring, avatar } = ringOf(screen);
    const badges = screen.getByTestId('shell.gold-badges');
    const words = badges.getByTestId('shell.gold-badges.badge.words');
    // Room for every badge's words; the desk's least; the narrow width's least.
    for (const width of [1920, 1200, 744]) {
      await page.viewport(width, 800);
      for (const name of ['projects', 'chat', 'dashboard']) {
        const tab = screen.getByTestId(`shell.screens.${name}`);
        await tab.click();
        await expect.element(tab).toHaveAttribute('aria-current', 'page');
        const at = `${name} at ${width}px`;
        expect(screen.getByTestId('shell.drawer-toggle').elements(), at).toHaveLength(width === 744 && name === 'projects' ? 1 : 0);
        // Too short a bar takes the badges' words, never the ring.
        await expect.poll(() => words.elements().map((each) => each.getBoundingClientRect().width > 1), { message: at }).toEqual(Array(4).fill(width === 1920));
        const [own, person] = [ring, avatar].map(boxOf);
        expect(own.width, at).toBeCloseTo(SIZE, 1);
        expect(own.height, at).toBeCloseTo(SIZE, 1);
        expect(person.x - own.right, at).toBeCloseTo(GAP, 1);
        expect(own.y + own.height / 2, at).toBeCloseTo(person.y + person.height / 2, 0);
        // The bar's last part ends where its padding starts: nothing ran past it.
        expect(person.right, at).toBeCloseTo(width - 20, 1);
        expect(boxOf(badges).right, at).toBeLessThanOrEqual(own.x);
      }
    }
  });

  test('stands on a phone in the home’s head, beside the avatar, in the top bar’s colours', async () => {
    await page.viewport(390, 844);
    const screen = await mount(<WholeHomeHead usage={usageOf({ share: 0.8 })} />);
    const { ring, track, arc, notch, avatar } = ringOf(screen);
    await expect.element(ring).toHaveAccessibleName(named(80));
    expect(strokeOf(arc)).toBe(cssColour(AMBER));
    expect(strokeOf(track)).toBe('rgba(255, 255, 255, 0.28)');
    expect(strokeOf(notch)).toBe(cssColour('hsl(var(--primary))'));
    const [own, person] = [ring, avatar].map(boxOf);
    expect(own.width).toBeCloseTo(SIZE * ZOOM, 0);
    expect(person.x - own.right).toBeCloseTo(GAP * ZOOM, 0);
    expect(own.y + own.height / 2).toBeCloseTo(person.y + person.height / 2, 0);
  });
});
